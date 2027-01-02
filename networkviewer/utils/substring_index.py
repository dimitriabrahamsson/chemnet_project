"""Fast "rows whose text contains X" lookups for repeated searches.

Connection lists check hundreds or thousands of names (researchers,
affiliations, universities) against the same set of studies. Running
``Series.str.contains`` once per name rescans every row each time, which for a
large funder took minutes. Here a column's text is joined into one string
once per DataFrame, and each name is found with ``str.find`` on that string.
The matching rule is unchanged: plain substring, case-sensitive unless a
``normalize`` function is given.
"""

import weakref
from array import array
from bisect import bisect_right

_SEPARATOR = '\n'
_SEPARATOR_BYTES = b'\n'


def _compact(rows):
    """Row numbers as a 4-byte array: a list of Python ints takes twice the memory."""
    return array('I', rows)


class SubstringIndex:
    """The rows' text joined into one UTF-8 string, searched with ``bytes.find``.

    Only this one copy of the text is kept (UTF-8 bytes take a quarter of the
    memory of a str holding one non-Latin character). Substring tests on UTF-8
    bytes give the same answers as on the text, because a character's bytes
    never match across another character's.
    """

    def __init__(self, values, normalize=None):
        self.missing = set()
        self.special = {}
        parts = []
        starts = array('Q')
        offset = 0
        for position, value in enumerate(values):
            if normalize is not None:
                text = normalize(value)
            elif isinstance(value, str):
                text = value
            else:
                # str.contains(..., na=False) never matches a missing value.
                text = ''
                self.missing.add(position)
            # Rows whose text contains the separator can't be searched in the
            # joined string without risking a match across rows; check them
            # one by one instead.
            if _SEPARATOR in text:
                self.special[position] = text
                encoded = b''
            else:
                encoded = text.encode('utf-8', 'surrogatepass')
            starts.append(offset)
            parts.append(encoded)
            offset += len(encoded) + 1
        starts.append(offset)
        self.normalize = normalize
        self.text = _SEPARATOR_BYTES.join(parts)
        self.starts = starts
        self.row_count = len(parts)
        self._token_rows = None

    def _row_bytes(self, i):
        return self.text[self.starts[i]:self.starts[i + 1] - 1]

    def _row_text(self, i):
        if i in self.special:
            return self.special[i]
        return self._row_bytes(i).decode('utf-8', 'surrogatepass')

    def _word_indexes(self):
        if self._token_rows is None:
            exact, prefixes, suffixes = {}, {}, {}
            for i in range(self.row_count):
                if i in self.missing:
                    continue
                for word in set(self._row_text(i).split(' ')):
                    exact.setdefault(word, []).append(i)
                    if len(word) >= 3:
                        prefix_rows = prefixes.setdefault(word[:3], [])
                        if not prefix_rows or prefix_rows[-1] != i:
                            prefix_rows.append(i)
                        suffix_rows = suffixes.setdefault(word[-3:], [])
                        if not suffix_rows or suffix_rows[-1] != i:
                            suffix_rows.append(i)
            for table in (exact, prefixes, suffixes):
                for key, rows in table.items():
                    table[key] = _compact(rows)
            self._token_rows = (exact, prefixes, suffixes)
        return self._token_rows

    def _candidates(self, target):
        """Rows that can contain ``target``, or None if no shortcut applies.

        Split on spaces, a target's inner words must appear as whole words
        in a matching row, its first word must end a word of the row, and
        its last word must start one. The smallest set of rows meeting one
        of these is enough to check.
        """
        words = target.split(' ')
        if len(words) < 2:
            return None
        exact, prefixes, suffixes = self._word_indexes()
        empty = ()
        options = [exact.get(word, empty) for word in words[1:-1] if word]
        first, last = words[0], words[-1]
        if len(first) >= 3:
            options.append(suffixes.get(first[-3:], empty))
        if len(last) >= 3:
            options.append(prefixes.get(last[:3], empty))
        if not options:
            return None
        return min(options, key=len)

    def _row_contains(self, i, target, target_bytes):
        if i in self.special:
            return target in self.special[i]
        return target_bytes in self._row_bytes(i)

    def positions(self, target):
        if self.normalize is not None:
            target = self.normalize(target)
        elif not isinstance(target, str):
            target = str(target)
        target_bytes = target.encode('utf-8', 'surrogatepass')
        if not target or _SEPARATOR in target:
            return [
                i for i in range(self.row_count)
                if i not in self.missing and self._row_contains(i, target, target_bytes)
            ]
        candidates = self._candidates(target)
        if candidates is not None:
            return [i for i in candidates if self._row_contains(i, target, target_bytes)]
        found = set(i for i, text in self.special.items() if target in text)
        text, starts = self.text, self.starts
        position = text.find(target_bytes)
        while position != -1:
            row = bisect_right(starts, position) - 1
            found.add(row)
            next_row = row + 1
            if next_row >= self.row_count:
                break
            position = text.find(target_bytes, starts[next_row])
        return sorted(found)


def casefold_text(value):
    """Case-insensitive matching: casefold a cell; missing cells match nothing."""
    return value.casefold() if isinstance(value, str) else ''


_CACHE = {}
# Indexes of the server's own tables (all studies), built when it starts and
# never evicted: _CACHE is cleared when it fills up with per-search subsets,
# and rebuilding an index of every study takes seconds.
_PINNED = {}


def pin_index(df, column, normalize=None):
    """Build the index for ``df[column]`` now and keep it for the life of the process."""
    cache_key = (id(df), column, normalize)
    index = SubstringIndex(df[column].tolist(), normalize=normalize)
    index._word_indexes()  # otherwise built by the first multi-word search
    _PINNED[cache_key] = (weakref.ref(df), index)


def _index_for(df, column, normalize):
    cache_key = (id(df), column, normalize)
    pinned = _PINNED.get(cache_key)
    if pinned is not None and pinned[0]() is df:
        return pinned[1]
    cached = _CACHE.get(cache_key)
    if cached is not None and cached[0]() is df:
        return cached[1]
    index = SubstringIndex(df[column].tolist(), normalize=normalize)
    if len(_CACHE) > 128:
        _CACHE.clear()
    _CACHE[cache_key] = (weakref.ref(df), index)
    return index


def rows_containing(df, column, target, normalize=None):
    """Rows of ``df`` whose ``column`` contains ``target`` as a substring."""
    return df.iloc[_index_for(df, column, normalize).positions(target)]


def count_unique_dois(df, positions):
    """Number of distinct DOIs among rows at ``positions``.

    Same result as ``len(df.iloc[positions].drop_duplicates(subset=['DOI']))``
    (missing DOIs count once), without building the intermediate DataFrame.
    """
    dois = _doi_list(df)
    seen = set()
    has_missing = False
    for position in positions:
        doi = dois[position]
        if doi is None or doi != doi:  # None or NaN
            has_missing = True
        else:
            seen.add(doi)
    return len(seen) + (1 if has_missing else 0)


_DOI_CACHE = {}


def _doi_list(df):
    cache_key = id(df)
    cached = _DOI_CACHE.get(cache_key)
    if cached is not None and cached[0]() is df:
        return cached[1]
    dois = df['DOI'].tolist()
    if len(_DOI_CACHE) > 128:
        _DOI_CACHE.clear()
    _DOI_CACHE[cache_key] = (weakref.ref(df), dois)
    return dois


def count_studies_containing(df, column, target, normalize=None):
    """Distinct DOIs among rows whose ``column`` contains ``target``."""
    return count_unique_dois(df, _index_for(df, column, normalize).positions(target))
