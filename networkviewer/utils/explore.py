"""What the search pages chart: one entity's studies, broken down by a view.

A search finds the studies of one chemical, funder, university or
researcher. The page then shows one *view* of those studies (their
chemicals, funders, institutions, researchers, co-authors or countries),
each item with its number of studies and how many of them are tied to
industry (an industry funder, an author with an industry affiliation, or
both; see ``industry_ties.py``). Filters narrow the studies first: years,
"only studies tied to industry", a chemical group, a funder type.

``StudyIndex`` parses every study once, when the server starts (and is saved
with the other derived tables, see ``network_functions``), so a view of a
large funder is a loop over prepared lists, not over text.
"""
import re
from collections import Counter, defaultdict
from functools import lru_cache

from . import industry_affiliations as ia
from .chemical_groups import in_group, is_non_chemical
from .chemical_matching import chemical_display_name, is_generic_chemical, parse_chemical_cell
from .derived_tables import split_affiliations, split_authors, split_funders, tidy_affiliation

VIEWS = ('chemicals', 'funders', 'institutions', 'researchers', 'coauthors', 'countries')
INDUSTRY_FILTERS = ('all', 'highlight', 'only')

# Parts of an affiliation that name a whole institution. Universities first,
# then other bodies; "Department of Chemistry" alone is not an institution.
_UNIVERSITY = re.compile(
    r'universit|universidad|universidade|universit[àa]|hochschule|polytechnic|politecnico|'
    r'institute of technology|\bcollege\b|école|ecole|\beth\b|\bepfl\b|\bkaist\b|\bmit\b',
    re.IGNORECASE,
)
_BODY = re.compile(
    r'\b(institute|institut|instituto|istituto|laborator|agency|academy|academia|survey|administration|'
    r'ministry|council|cent(er|re)|centro|hospital|museum|commission|authority|service|'
    r'organi[sz]ation|bureau|office|national lab|research station|observatory)\b',
    re.IGNORECASE,
)
_SUBUNIT = re.compile(
    r'^(department|dept\.?|school|faculty|division|section|group|program|unit|chair|lab\b|college of|'
    r'(state |provincial |ministry of education |moe )?key lab)',
    re.IGNORECASE,
)


def _clean(part):
    return re.sub(r'\s+', ' ', part).strip(' ,;.-')


@lru_cache(maxsize=300000)
def institutions_in_entry(entry):
    """Institutions named in one author's affiliation entry, in order.

    Each organisation unit gives at most one name: the company for an
    industry unit, else the part naming a university, else the last part
    naming another body (agency, institute, laboratory...). Parts with
    digits are addresses and are skipped.
    """
    names = []
    for unit in ia.organisation_units(entry):
        hit = ia.classify_unit(unit)
        name = hit[0] if hit else ''
        if not name:
            parts = [_clean(part) for part in unit.split(',')]
            parts = [part for part in parts if part and not re.search(r'\d', part) and len(part) > 3]
            universities = [part for part in parts if _UNIVERSITY.search(part) and not _SUBUNIT.match(part)]
            bodies = [part for part in parts if _BODY.search(part) and not _SUBUNIT.match(part)]
            name = universities[0] if universities else (bodies[-1] if bodies else '')
        if name and name not in names:
            names.append(name)
    return tuple(names)


def is_university_name(name):
    return bool(_UNIVERSITY.search(name or ''))


class StudyIndex:
    """Per-study lists for every view, built once from the study table."""

    # The parsed lists, which state() saves and from_state() restores.
    STATE = ('funders', 'authors', 'chemicals', 'institutions', 'countries',
             'institution_label', 'institution_studies', 'chemical_studies')

    def __init__(self, main, ties, categorize, canonical_chemical_names, countries_of):
        self.ties = ties
        self.categorize = categorize
        n = len(main)
        column = lambda name: list(main[name].fillna('')) if name in main.columns else [''] * n  # noqa: E731
        self.years = ties.years
        self.groups = ties.groups
        self.funders = [split_funders(text) for text in column('Funding Sources')]
        self.authors = [[a for a in split_authors(text) if a] for text in column('Authors')]
        self.chemicals = []
        for cell in column('Chemicals with InChIKey'):
            seen, items = set(), []
            for name, key in parse_chemical_cell(cell):
                if not name or is_non_chemical(name):
                    continue
                token = f'key:{key}' if key else f'name:{name.lower()}'
                if token in seen:
                    continue
                seen.add(token)
                label = canonical_chemical_names.get(key.upper()) if key else None
                items.append(label or chemical_display_name(name))
            self.chemicals.append(items)
        self.institutions, self.countries = [], []
        for text in column('Affiliations'):
            entries = [tidy_affiliation(e) for e in split_affiliations(text)]
            entries = [e for e in entries if e]
            names = []
            for entry in dict.fromkeys(entries):
                for name in institutions_in_entry(entry):
                    if name not in names:
                        names.append(name)
            self.institutions.append(names)
            found = [c for c in countries_of(list(dict.fromkeys(entries))) if c and c != 'Not Recognized']
            self.countries.append(list(dict.fromkeys(found)))
        # Spellings of one institution differ in case and punctuation; show
        # the most used one.
        spellings = defaultdict(Counter)
        for names in self.institutions:
            for name in names:
                spellings[_key(name)][name] += 1
        self.institution_label = {key: counts.most_common(1)[0][0] for key, counts in spellings.items()}
        self.institution_studies = Counter(_key(name) for names in self.institutions for name in names)
        self.chemical_studies = Counter(name for names in self.chemicals for name in names)

    def state(self):
        """The parsed lists (no functions), to save between server starts."""
        return {name: getattr(self, name) for name in self.STATE}

    @classmethod
    def from_state(cls, state, ties, categorize):
        """A StudyIndex from state(), without parsing the studies again."""
        index = cls.__new__(cls)
        index.ties = ties
        index.categorize = categorize
        index.years = ties.years
        index.groups = ties.groups
        for name in cls.STATE:
            setattr(index, name, state[name])
        return index

    # -- filters ---------------------------------------------------------------
    def filter_positions(self, positions, industry='all', year_from=None, year_to=None):
        kept = []
        for position in dict.fromkeys(positions):
            year = self.years[position]
            if year_from is not None and (year is None or year < year_from):
                continue
            if year_to is not None and (year is None or year > year_to):
                continue
            if industry == 'only' and self.groups[position] == 'neither':
                continue
            kept.append(position)
        return kept

    # -- one view ----------------------------------------------------------------
    def view(self, positions, view, exclude=(), chemical_group='All', funder_type='all', limit=300):
        """Items of ``view`` in the studies at ``positions``, most studies first."""
        counts = defaultdict(lambda: [0, 0, 0, 0])  # studies, funded, authored, any
        labels = {}
        categories = {}
        exclude = {_key(name) for name in exclude}
        funder_type = (funder_type or 'all').strip().lower()
        for position in positions:
            group = self.groups[position]
            funded = group in ('funded', 'both')
            authored = group in ('authored', 'both')
            for name in self._items(position, view):
                key = _key(name)
                if not key or key in exclude:
                    continue
                if view == 'chemicals' and chemical_group != 'All' and not in_group(name, chemical_group):
                    continue
                if view == 'funders':
                    category = categories.get(key) or self.categorize(name)
                    if funder_type != 'all' and category.lower() != funder_type:
                        continue
                    categories[key] = category
                row = counts[key]
                labels.setdefault(key, name)
                row[0] += 1
                row[1] += funded
                row[2] += authored
                row[3] += funded or authored
        if view == 'institutions':
            labels = {key: self.institution_label.get(key, label) for key, label in labels.items()}
        items = [
            {
                'name': labels[key], 'studies': s, 'industry_funded': f, 'industry_authored': a, 'industry_any': t,
                **({'category': categories[key]} if key in categories else {}),
            }
            for key, (s, f, a, t) in counts.items()
        ]
        # Elements and broad words ("Carbon (C)", "Oxygen (O)") are in most
        # studies; they go after the specific chemicals, so the top of the
        # ranking says what a funder or institution studies.
        generic = (lambda item: is_generic_chemical(item['name'])) if view == 'chemicals' else (lambda item: False)
        items.sort(key=lambda item: (generic(item), -item['studies'], -item['industry_any'], item['name'].casefold()))
        return items[:limit], len(items)

    def _items(self, position, view):
        if view == 'chemicals':
            return self.chemicals[position]
        if view == 'funders':
            return self.funders[position]
        if view == 'institutions':
            return self.institutions[position]
        if view in ('researchers', 'coauthors'):
            return self.authors[position]
        if view == 'countries':
            return self.countries[position]
        return ()

    def tie_summary(self, positions):
        counts = Counter(self.groups[position] for position in positions)
        return {group: counts.get(group, 0) for group in ('both', 'funded', 'authored', 'neither')}

    def year_range(self, positions):
        years = [self.years[p] for p in positions if self.years[p] is not None]
        return [min(years), max(years)] if years else None


def _key(name):
    return re.sub(r'[\s.,]+', ' ', str(name or '')).strip().casefold()


def rank_names(query, names, counts, limit=8):
    """Names containing ``query`` (case ignored): whole-word and prefix matches first, then most studies."""
    q = query.strip().casefold()
    if not q:
        return []
    scored = []
    for name in names:
        folded = name.casefold()
        at = folded.find(q)
        if at < 0:
            continue
        exact = folded == q
        word_start = at == 0 or not folded[at - 1].isalnum()
        # An acronym in brackets counts as the start: "pfo" finds
        # "Perfluorooctanoic acid (PFOA)" as readily as "PFO4DA".
        at_start = at == 0 or folded[at - 1] == '('
        scored.append((not exact, not word_start, not at_start, -counts.get(name, 0), len(name), name))
    scored.sort()
    return [entry[-1] for entry in scored[:limit]]
