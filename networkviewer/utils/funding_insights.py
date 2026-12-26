"""Numbers behind the charts on the Data Charts page.

Every count is a number of studies: a funder or chemical class listed
several times on one paper counts once for that paper.
"""
from collections import Counter, defaultdict

from .chemical_groups import CLASS_GROUPS, chemical_groups
from .funding_stats import FUNDING_PLACEHOLDERS

CORPORATE = 'Company'
INDUSTRY_BACKED = 'Industry Nonprofit'
GOVERNMENT = 'Government'
INDUSTRY_TYPES = (CORPORATE, INDUSTRY_BACKED)


def _split(text):
    return [part.strip() for part in str(text or '').split(';') if part.strip()]


def _year(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def compute_funding_insights(funding_sources, years, chemicals, classifications, top_n=15, tie_groups=None):
    """Industry share by year, chemical classes by funder type, top industry funders.

    The three inputs are parallel columns of the study table. ``tie_groups``
    (optional, parallel too) is each study's group from ``IndustryTies``
    (``both``/``funded``/``authored``/``neither``); with it each chemical
    class also gets the number of its studies in each group, over every
    study (funding data or not), so a class's industry share is measured
    against its own size.
    """
    by_year = defaultdict(Counter)
    totals = Counter()
    class_counts = {GOVERNMENT: Counter(), 'Industry': Counter()}
    # Every study, by chemical class and industry-tie group.
    class_ties = defaultdict(Counter)
    tie_totals = Counter()
    if tie_groups is None:
        tie_groups = [None] * len(funding_sources)
    funder_studies = Counter()
    funder_type = {}
    funder_years = defaultdict(Counter)
    funder_classes = defaultdict(Counter)

    for sources_text, year_value, chemicals_text, tie in zip(funding_sources, years, chemicals, tie_groups):
        sources = {
            source for source in _split(sources_text)
            if source.lower() not in FUNDING_PLACEHOLDERS
        }
        types = {}
        for source in sources:
            types[source] = classifications.get(source, 'Unknown')
        kinds = set(types.values())
        industry = bool(kinds & set(INDUSTRY_TYPES))
        if not sources and tie is None:
            continue
        classes = set()
        for name in set(_split(chemicals_text)):
            classes |= chemical_groups(name) & set(CLASS_GROUPS)
        if tie is not None and classes:
            tie_totals['classStudies'] += 1
            tie_totals['classStudies_' + tie] += 1
            for group in classes:
                class_ties[group]['studies'] += 1
                class_ties[group][tie] += 1
        if not sources:
            continue
        year = _year(year_value)

        flags = {
            'funded': True,
            'corporate': CORPORATE in kinds,
            'industryBacked': INDUSTRY_BACKED in kinds,
            'industry': industry,
            'government': GOVERNMENT in kinds,
        }
        for key, value in flags.items():
            if value:
                totals[key] += 1
                if year is not None:
                    by_year[year][key] += 1
        if flags['government']:
            class_counts[GOVERNMENT].update(classes)
        if industry:
            class_counts['Industry'].update(classes)

        for source, kind in types.items():
            if kind not in INDUSTRY_TYPES:
                continue
            funder_type[source] = kind
            funder_studies[source] += 1
            funder_classes[source].update(classes)
            if year is not None:
                funder_years[source][year] += 1

    year_list = sorted(by_year)
    keys = ('funded', 'corporate', 'industryBacked', 'industry')
    gov_total = totals['government'] or 1
    ind_total = totals['industry'] or 1
    class_rows = [
        {
            'name': group,
            'government': class_counts[GOVERNMENT][group],
            'industry': class_counts['Industry'][group],
            'governmentShare': round(class_counts[GOVERNMENT][group] / gov_total * 100, 1),
            'industryShare': round(class_counts['Industry'][group] / ind_total * 100, 1),
            **({
                'studies': class_ties[group]['studies'],
                'tieBoth': class_ties[group]['both'],
                'tieFunded': class_ties[group]['funded'],
                'tieAuthored': class_ties[group]['authored'],
            } if tie_totals['classStudies'] else {}),
        }
        for group in CLASS_GROUPS
    ]
    top = sorted(funder_studies, key=lambda name: (-funder_studies[name], name.lower()))[:top_n]
    return {
        'totals': {
            **{key: totals[key] for key in keys + ('government',)},
            # Studies mentioning any chemical class, and those with an industry tie.
            **({
                'classStudies': tie_totals['classStudies'],
                'classStudiesTied': sum(tie_totals['classStudies_' + g] for g in ('both', 'funded', 'authored')),
            } if tie_totals['classStudies'] else {}),
        },
        'years': [{'year': year, **{key: by_year[year][key] for key in keys}} for year in year_list],
        'chemicalClasses': class_rows,
        'topIndustryFunders': [
            {
                'name': name,
                'type': funder_type[name],
                'studies': funder_studies[name],
                'years': {str(year): count for year, count in sorted(funder_years[name].items())},
                'classes': {group: funder_classes[name][group] for group in CLASS_GROUPS if funder_classes[name][group]},
            }
            for name in top
        ],
    }


# Spellings of one country that the affiliation parser keeps apart.
COUNTRY_ALIASES = {'Korea': 'South Korea'}
TIE_GROUPS = ('both', 'funded', 'authored', 'neither')


def compute_country_ties(study_countries, tie_groups, min_studies=300):
    """Industry ties of the studies with an author in each country.

    ``study_countries`` holds each study's author countries and
    ``tie_groups`` its ``IndustryTies`` group, in the same order. A study
    counts once for every country among its authors. Countries with fewer
    than ``min_studies`` studies are left out of the list (their studies
    still count in the totals).
    """
    by_country = defaultdict(Counter)
    totals = Counter()
    for countries, tie in zip(study_countries, tie_groups):
        names = {COUNTRY_ALIASES.get(name, name) for name in countries or () if name}
        totals['studies'] += 1
        if not names:
            continue
        totals['withCountry'] += 1
        if tie != 'neither':
            totals['withCountryTied'] += 1
        for name in names:
            by_country[name]['studies'] += 1
            by_country[name][tie] += 1
    rows = [
        {
            'name': name,
            'studies': counts['studies'],
            'tieBoth': counts['both'],
            'tieFunded': counts['funded'],
            'tieAuthored': counts['authored'],
        }
        for name, counts in by_country.items()
        if counts['studies'] >= min_studies
    ]
    rows.sort(key=lambda row: (-row['studies'], row['name']))
    return {'totals': dict(totals), 'minStudies': min_studies, 'countries': rows}
