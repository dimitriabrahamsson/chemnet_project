"""Industry funding and industry-affiliated authors, study by study.

Each study falls in one of four groups:

* ``both``: an industry funder is named and an author lists an industry affiliation;
* ``funded``: an industry funder is named, no author lists an industry affiliation;
* ``authored``: an author lists an industry affiliation, no industry funder is named;
* ``neither``.

"Industry" means the Corporate (``Company``) and Industry-backed
(``Industry Nonprofit``) types, for funders (from the classifications) and
for affiliations (from ``industry_affiliations.py``).

The affiliation scan takes several seconds for the whole table, so its
result is saved next to the other cached data and reused while the
affiliations and this code are unchanged.
"""
import hashlib
import json
import logging
import os
from collections import Counter, defaultdict

from . import industry_affiliations as ia
from .derived_tables import split_authors, split_funders

logger = logging.getLogger(__name__)

INDUSTRY_TYPES = (ia.COMPANY, ia.INDUSTRY_NONPROFIT)
GROUPS = ('both', 'funded', 'authored', 'neither')

# Bump when the affiliation rules change, so cached results are rebuilt.
RULES_VERSION = '1'


def _fingerprint(authors, affiliations):
    digest = hashlib.sha1(RULES_VERSION.encode())
    with open(ia.__file__, 'rb') as handle:
        digest.update(handle.read())
    for author_text, affiliation_text in zip(authors, affiliations):
        digest.update(str(author_text).encode('utf-8', 'replace'))
        digest.update(b'\x00')
        digest.update(str(affiliation_text).encode('utf-8', 'replace'))
        digest.update(b'\x01')
    return digest.hexdigest()


def scan_affiliations(authors, affiliations, cache_file=None):
    """``study_industry_affiliations`` for every study, reusing ``cache_file`` when it matches."""
    authors = list(authors)
    affiliations = list(affiliations)
    fingerprint = _fingerprint(authors, affiliations)
    if cache_file and os.path.exists(cache_file):
        try:
            with open(cache_file, encoding='utf-8') as handle:
                cached = json.load(handle)
            if cached.get('fingerprint') == fingerprint and len(cached.get('studies', [])) == len(authors):
                return cached['studies']
        except Exception as exc:  # a bad cache is rebuilt, never fatal
            logger.warning('Ignoring industry affiliation cache %s: %s', cache_file, exc)
    studies = [
        ia.study_industry_affiliations(split_authors(author_text), affiliation_text)
        for author_text, affiliation_text in zip(authors, affiliations)
    ]
    if cache_file:
        try:
            os.makedirs(os.path.dirname(cache_file), exist_ok=True)
            with open(cache_file, 'w', encoding='utf-8') as handle:
                json.dump({'fingerprint': fingerprint, 'studies': studies}, handle, ensure_ascii=False)
        except Exception as exc:
            logger.warning('Could not write industry affiliation cache %s: %s', cache_file, exc)
    return studies


def industry_funders(funding_text, classifications):
    """Funders of one study whose type is Corporate or Industry-backed."""
    return [name for name in split_funders(funding_text) if classifications.get(name, 'Unknown') in INDUSTRY_TYPES]


def group_of(funded, authored):
    if funded and authored:
        return 'both'
    if funded:
        return 'funded'
    if authored:
        return 'authored'
    return 'neither'


class IndustryTies:
    """Per-study industry ties for the study table ``main`` (positions, not labels)."""

    def __init__(self, main, classifications, cache_file=None):
        self.main = main
        column = lambda name: main[name].fillna('') if name in main.columns else [''] * len(main)  # noqa: E731
        self.affiliations = scan_affiliations(column('Authors'), column('Affiliations'), cache_file)
        funding = list(column('Funding Sources'))
        self.funders = [industry_funders(text, classifications) for text in funding]
        # Studies whose funding data names any funder at all. Without it, "no
        # industry funder" only means the funding is unknown.
        self.has_funding = [bool(split_funders(text)) for text in funding]
        self.groups = [
            group_of(bool(funders), bool(found['organisations']))
            for funders, found in zip(self.funders, self.affiliations)
        ]
        self.years = []
        for value in column('Year'):
            try:
                self.years.append(int(float(value)))
            except (TypeError, ValueError):
                self.years.append(None)
        self.by_organisation = defaultdict(list)
        for position, found in enumerate(self.affiliations):
            for organisation in found['organisations']:
                self.by_organisation[organisation['name']].append(position)

    # -- one study ---------------------------------------------------------
    def study(self, position):
        row = self.main.iloc[position]

        def text(name):
            value = row.get(name, '')
            return '' if value is None or (isinstance(value, float) and value != value) else str(value).strip()

        found = self.affiliations[position]
        return {
            'title': text('Title') or 'Untitled study',
            'year': self.years[position],
            'journal': text('Journal') or None,
            'has_funding_data': self.has_funding[position],
            'doi': text('DOI') or None,
            'url': text('URL') or None,
            'group': self.groups[position],
            'industry_funders': self.funders[position],
            'organisations': [
                {**organisation, 'family_name': ia.family_name(organisation['family'])}
                for organisation in found['organisations']
            ],
            'per_author': found['per_author'],
            'authors_with_industry': found['authors_with_industry'],
        }

    # -- a set of studies ----------------------------------------------------
    def summary(self, positions, study_limit=200, organisation_limit=15):
        """Group counts, top organisations and the studies with industry authors."""
        positions = self._unique(positions)
        counts = Counter(self.groups[position] for position in positions)
        organisations = Counter()
        details = {}
        for position in positions:
            for organisation in self.affiliations[position]['organisations']:
                organisations[organisation['name']] += 1
                details.setdefault(organisation['name'], organisation)
        authored = [position for position in positions if self.groups[position] in ('both', 'authored')]
        authored.sort(key=lambda position: (-(self.years[position] or 0), position))
        return {
            'studies': len(positions),
            'groups': {group: counts.get(group, 0) for group in GROUPS},
            # "Industry author only" studies split by whether any funding is listed.
            'authored_only_with_funding_data': sum(
                1 for position in positions if self.groups[position] == 'authored' and self.has_funding[position]
            ),
            'authored_only_without_funding_data': sum(
                1 for position in positions if self.groups[position] == 'authored' and not self.has_funding[position]
            ),
            'top_organisations': [
                {
                    'name': name,
                    'type': details[name]['type'],
                    'family_name': ia.family_name(details[name]['family']),
                    'studies': count,
                }
                for name, count in sorted(organisations.items(), key=lambda item: (-item[1], item[0].casefold()))
                [:organisation_limit]
            ],
            'authored_studies': [self.study(position) for position in authored[:study_limit]],
            'authored_total': len(authored),
        }

    def by_year(self):
        """Group counts for each year, all studies."""
        table = defaultdict(Counter)
        for year, group in zip(self.years, self.groups):
            if year is not None:
                table[year][group] += 1
        return [
            {'year': year, **{group: table[year].get(group, 0) for group in GROUPS}}
            for year in sorted(table)
        ]

    def organisation_for_funder(self, funder_name):
        """The affiliation organisation that a funder name stands for, if any ("Dow Chemical Company" -> "Dow")."""
        hit = ia.classify_unit(str(funder_name or '').strip())
        if hit and hit[0] in self.by_organisation:
            return hit[0]
        target = str(funder_name or '').casefold().strip()
        for name in self.by_organisation:
            if name.casefold() == target:
                return name
        return None

    def organisation_authors(self, organisation, funder_positions=(), study_limit=200):
        """Studies with an author affiliated with ``organisation``, and how many name it (or any industry) as funder."""
        positions = self.by_organisation.get(organisation, [])
        funded_by_it = set(funder_positions)
        also_funded = sum(1 for position in positions if position in funded_by_it)
        no_industry_funder = sum(1 for position in positions if not self.funders[position])
        no_funding_data = sum(1 for position in positions if not self.has_funding[position])
        ordered = sorted(positions, key=lambda position: (-(self.years[position] or 0), position))
        return {
            'organisation': organisation,
            'studies': len(positions),
            'also_funded_by_it': also_funded,
            'no_industry_funder': no_industry_funder,
            # Of no_industry_funder: funders are listed, none of them industry.
            'other_funders_only': no_industry_funder - no_funding_data,
            # Of no_industry_funder: no funding information at all.
            'no_funding_data': no_funding_data,
            'study_list': [self.study(position) for position in ordered[:study_limit]],
        }

    @staticmethod
    def _unique(positions):
        return list(dict.fromkeys(int(position) for position in positions))
