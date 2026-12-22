"""Keep names in their published capitalization, one spelling per name.

The site used to casefold every text column of main.csv so that lookups
could compare plain strings, which made every university, funder and
researcher show up in lower case. Names now keep their capitalization.
Where one name is written with different capitals in different papers
("University of Toronto", "UNIVERSITY OF TORONTO"), every copy is set to
the most common spelling, so grouping by name works as before.
"""
import collections
import re

# How each column's cell splits into names. The separators are kept.
_SPLITTERS = {
    'Funding Sources': re.compile(r'(\s*;\s*)'),
    # Split on commas too, so every piece later cut out of an affiliation
    # (a university, a country) has one spelling.
    'Affiliations': re.compile(r'(\s*[|;,]\s*)'),
    'Authors': re.compile(r'(\s*,\s*)'),
}


def _score(spelling, count):
    # Most common first; on a tie prefer mixed case over ALL CAPS or all lower.
    mixed = spelling != spelling.lower() and spelling != spelling.upper()
    return (count, mixed, spelling)


def preferred_spellings(names):
    """casefolded name -> its most common spelling among ``names``."""
    counts = collections.defaultdict(collections.Counter)
    for name in names:
        if name:
            counts[name.casefold()][name] += 1
    return {
        key: max(spellings.items(), key=lambda item: _score(*item))[0]
        for key, spellings in counts.items()
    }


def unify_case(series, column):
    """Rewrite each name in ``series`` with its preferred spelling."""
    splitter = _SPLITTERS[column]
    cells = series.tolist()
    pieces = [splitter.split(cell) if isinstance(cell, str) else None for cell in cells]
    names = (piece for parts in pieces if parts for piece in parts[0::2])
    preferred = preferred_spellings(names)

    def rebuild(parts, original):
        if parts is None:
            return original
        parts[0::2] = [preferred.get(piece.casefold(), piece) if piece else piece for piece in parts[0::2]]
        return ''.join(parts)

    return series.__class__(
        [rebuild(parts, cell) for parts, cell in zip(pieces, cells)],
        index=series.index, name=series.name,
    )


class CaseInsensitiveDict(dict):
    """A dict whose string keys match regardless of case (keys are casefolded)."""

    @staticmethod
    def _key(key):
        return key.strip().casefold() if isinstance(key, str) else key

    def __init__(self, data=()):
        super().__init__()
        items = data.items() if hasattr(data, 'items') else data
        for key, value in items:
            self[key] = value

    def __setitem__(self, key, value):
        super().__setitem__(self._key(key), value)

    def __getitem__(self, key):
        return super().__getitem__(self._key(key))

    def __contains__(self, key):
        return super().__contains__(self._key(key))

    def get(self, key, default=None):
        return super().get(self._key(key), default)

    def setdefault(self, key, default=None):
        return super().setdefault(self._key(key), default)

    def pop(self, key, *args):
        return super().pop(self._key(key), *args)
