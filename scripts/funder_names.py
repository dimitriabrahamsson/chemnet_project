"""Repair funder names whose accented letters CrossRef stored as '?'.

CrossRef's funder names for some ES&T papers have every non-ASCII letter
replaced by one or more '?' ("Bundesministerium f?r Bildung und Forschung",
"Funda??o para a Ci?ncia"). A few others are UTF-8 read as Latin-1
("ForskningsrÃ¥d"). This module puts the letters back, in three steps:

1. Whole name: if the dataset also holds the same name spelled correctly,
   where each run of n '?' stands for 1 to n non-ASCII letters, use the
   most common such spelling.
2. Word by word: each word with '?' is matched the same way against words
   seen spelled correctly in the dataset's funders, affiliations, authors and
   titles, plus ``EXTRA_WORDS`` for words the dataset never spells right.
3. Punctuation: "Canada?s" gets an apostrophe, "?Pioneer?" quotation marks,
   and "of?Hunan" a space (CrossRef's '?' for a non-breaking space).

A '?' that none of these explain is left as it is, so nothing is guessed.
"""
import collections
import re

# Words seen only with '?' in the dataset, spelled correctly (lower case).
EXTRA_WORDS = """
umeå miljø miljøvetenskaplig fødevareministeriet fødevarer strålsäkerhetsmyndigheten
kärnbränslehantering österreichische ørsted québec santé sûreté nucléaire médicale
française biodiversité université études écologique ministère ministério educação
ciência ciências fundação à agència gestió informació säätiö skłodowska školství
mládeže tělovýchovy vysoké učení technické jihočeská českých budějovicích
württemberg neuchâtel ångpanneföreningens växjö östgöta rütli rhône pyrénées
oréal krusé výskumu športu školstva mezinárodní jihomoravské för
københavns ministerråd miljøministeriet materialprüfungs innovationsförderung
eidgenössisches věd české česká ucení jihoceská ceských budejovicích ceská financí
ympäristöministeriö ympäristötutkimuksen nordområdesenter miljøforskning taarbæk
métropole écologie écosystèmes méditerranéens interministériel dirección aeronáutica
compañía española petróleos consellería educación ordenación comissió innovació
tecnològica région aménagement béarn étrangères
undersøgelser grønland agroøkologi zürcher niederösterreichische secretaría
""".split()

# Whole names the word rules can't settle.
NAME_OVERRIDES = {
    'Vereniging van Rivier?water?bedrijven': 'Vereniging van Rivierwaterbedrijven',
    'Vysok? Ucen? Technick? v Brne': 'Vysoké Učení Technické v Brně',
}

_WORD = re.compile(r"[^\W\d_]+")
_NON_ASCII = re.compile(r'[^\x00-\x7f]')
_MOJIBAKE = re.compile('[ÃÂ]|â€')


def _pattern(text, flags=0):
    """Regex where each run of n '?' matches 1 to n non-ASCII characters."""
    pieces = re.split(r'(\?+)', text)
    body = ''.join(
        f'[^\\x00-\\x7f]{{1,{len(piece)}}}' if piece.startswith('?') else re.escape(piece)
        for piece in pieces
    )
    return re.compile(f'^{body}$', flags)


def fix_mojibake(text):
    """Undo UTF-8 that was decoded as Latin-1 or cp1252 ("ForskningsrÃ¥d")."""
    if not isinstance(text, str) or not _MOJIBAKE.search(text):
        return text
    for codec in ('cp1252', 'latin-1'):
        try:
            return text.encode(codec).decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return text


def split_funders(cell):
    return [part.strip() for part in cell.split(';') if part.strip()] if isinstance(cell, str) else []


class FunderNameRepair:
    def __init__(self, funder_cells, reference_texts=()):
        names = collections.Counter(name for cell in funder_cells for name in split_funders(cell))
        self.good_names = {name: count for name, count in names.items() if '?' not in name}
        self.good_by_length = collections.defaultdict(list)
        for name in self.good_names:
            if _NON_ASCII.search(name):
                self.good_by_length[len(name)].append(name)
        self.words = collections.Counter()
        # For each accented word, the other words it appears beside, so that
        # "f?r" reads "för" next to Swedish words and "für" next to German ones.
        self.neighbours = collections.defaultdict(collections.Counter)

        def learn(text, weight):
            words = [word.lower() for word in _WORD.findall(text)]
            for word in words:
                self.words[word] += weight
                if _NON_ASCII.search(word):
                    self.neighbours[word].update(other for other in words if other != word)

        for name, count in self.good_names.items():
            learn(name, count)
        for text in reference_texts:
            if isinstance(text, str) and _NON_ASCII.search(text):
                for piece in re.split(r'[;|]', text):
                    if _NON_ASCII.search(piece):
                        learn(piece, 1)
        for word in EXTRA_WORDS:
            self.words[word] += 1
        self.accented_words = [word for word in self.words if _NON_ASCII.search(word)]
        self._cache = {}

    def _whole_name(self, name):
        pattern = _pattern(name)
        shortest = len(name) - name.count('?') + len(re.findall(r'\?+', name))
        candidates = [
            good for length in range(shortest, len(name) + 1)
            for good in self.good_by_length.get(length, ()) if pattern.match(good)
        ]
        return max(candidates, key=self.good_names.get) if candidates else None

    def _word(self, word, title_case, context):
        pattern = _pattern(word.lower())
        candidates = [known for known in self.accented_words if pattern.match(known)]
        if not candidates:
            return None

        def score(known):
            neighbours = self.neighbours.get(known, {})
            return (sum(1 for other in context if neighbours.get(other)), self.words[known])

        fixed = max(candidates, key=score)
        if word.isupper() and len(word) > 1:
            return fixed.upper()
        if word[:1].isupper() or (word[:1] == '?' and title_case):
            return fixed[:1].upper() + fixed[1:]
        return fixed

    @staticmethod
    def _separators(name):
        """'?' that stands for punctuation or a space rather than a letter."""
        # l?Industrie, l???Eau, d?Etudes -> l’Industrie
        name = re.sub(r"\b([ldLD])\?+(?=[A-ZÀ-Ý])", r"\1’", name)
        # of?Hunan, f?r?Strategisk, Biwa?Yodo -> a space before a capitalised word
        name = re.sub(r"(?<=[A-Za-z?])\?+(?=[A-Z][a-z])",
                      lambda m: ' ' if m.start() and name[m.start() - 1].isalpha() else m.group(0), name)
        # "Formation ? la Recherche", "Amparo ? Pesquisa" -> à ; any other lone ? -> dash
        name = re.sub(r" \?+ (?=(la|le|les|l’|Pesquisa)\b)", " à ", name)
        name = re.sub(r" \?+ (?=[A-Z])", " – ", name)
        return name

    def _punctuation(self, name):
        known = lambda w: w.lower() in self.words or w.lower() in self._ascii_words
        # Children?s, Canada?s -> apostrophe, when the word before is a known word.
        name = re.sub(r"\bXi\?an\b", "Xi’an", name)
        name = re.sub(r"\b([A-Za-z]+)\?+(s)\b",
                      lambda m: f"{m.group(1)}’{m.group(2)}" if known(m.group(1)) else m.group(0), name)
        # l?Industrie, d?Etudes -> l’Industrie
        name = re.sub(r"\b([ld])\?(?=[A-Z])", r"\1’", name)
        # ?Pioneer? / ???One Hundred Talents??? -> quotation marks
        name = re.sub(r"(^|[\s(])\?+(?=[A-Za-z0-9])([^?]*?[^\s?])\?+(?=$|[\s),.])", r"\1“\2”", name)
        # for??Environmental -> space, when both sides are known words
        name = re.sub(r"\b([A-Za-z]{2,})\?+([A-Za-z]{2,})\b",
                      lambda m: f"{m.group(1)} {m.group(2)}" if known(m.group(1)) and known(m.group(2)) else m.group(0),
                      name)
        return name

    def repair_name(self, name):
        if '?' not in name:
            return fix_mojibake(name)
        if name in self._cache:
            return self._cache[name]
        fixed = NAME_OVERRIDES.get(name) or self._whole_name(name)
        if fixed is None:
            parts = re.split(r"([^\w?]+)", self._separators(name))
            words = [part for part in parts if _WORD.search(part)]
            title_case = sum(w[:1].isupper() for w in words) * 2 >= len(words)
            first = words[0] if words else None
            context = {w.lower() for part in words if '?' not in part for w in _WORD.findall(part)}
            parts = [
                (self._word(part, title_case or part is first, context) or part) if '?' in part and _WORD.search(part) else part
                for part in parts
            ]
            fixed = self._punctuation(''.join(parts))
        self._cache[name] = fixed
        return fixed

    @property
    def _ascii_words(self):
        if not hasattr(self, '_ascii'):
            self._ascii = {w.lower() for name in self.good_names for w in _WORD.findall(name)}
        return self._ascii

    def repair_cell(self, cell):
        if not isinstance(cell, str):
            return cell
        return '; '.join(self.repair_name(name) for name in split_funders(cell))
