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
    (``both``/``funded``/``authored``/``neither``); with it the chemical
    classes are also counted for studies with an industry-affiliated author
    and for government-funded studies with no industry tie at all.
    """
    by_year = defaultdict(Counter)
    totals = Counter()
    class_counts = {GOVERNMENT: Counter(), 'Industry': Counter(), 'GovernmentOnly': Counter(), 'Authored': Counter()}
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
        authored = tie in ('both', 'authored')
        if not sources and not authored:
            continue
        classes = set()
        for name in set(_split(chemicals_text)):
            classes |= chemical_groups(name) & set(CLASS_GROUPS)
        if tie is not None:
            if authored:
                tie_totals['industryAuthored'] += 1
                class_counts['Authored'].update(classes)
            if industry or authored:
                tie_totals['anyIndustryTie'] += 1
            elif GOVERNMENT in kinds:
                tie_totals['governmentOnly'] += 1
                class_counts['GovernmentOnly'].update(classes)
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
    gov_only_total = tie_totals['governmentOnly'] or 1
    authored_total = tie_totals['industryAuthored'] or 1
    class_rows = [
        {
            'name': group,
            'government': class_counts[GOVERNMENT][group],
            'industry': class_counts['Industry'][group],
            'governmentShare': round(class_counts[GOVERNMENT][group] / gov_total * 100, 1),
            'industryShare': round(class_counts['Industry'][group] / ind_total * 100, 1),
            'governmentOnly': class_counts['GovernmentOnly'][group],
            'governmentOnlyShare': round(class_counts['GovernmentOnly'][group] / gov_only_total * 100, 1),
            'authored': class_counts['Authored'][group],
            'authoredShare': round(class_counts['Authored'][group] / authored_total * 100, 1),
        }
        for group in CLASS_GROUPS
    ]
    top = sorted(funder_studies, key=lambda name: (-funder_studies[name], name.lower()))[:top_n]
    return {
        'totals': {
            **{key: totals[key] for key in keys + ('government',)},
            **{key: tie_totals[key] for key in ('governmentOnly', 'industryAuthored', 'anyIndustryTie')},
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
