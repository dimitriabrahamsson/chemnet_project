"""Per-study funding counts shared by the charts and the funding table."""
from collections import Counter


CATEGORY_ORDER = ('Government', 'University', 'Foundation', 'Company', 'Industry Nonprofit', 'Unknown')


FUNDING_PLACEHOLDERS = frozenset({'not found', 'not found.', 'please see the attached file', 'please see the attached file.'})


def compute_funding_stats(funding_sources, classifications):
    """Count funders once per study, skipping "not found" placeholders.

    Returns (category_totals, source_counts_by_category, summary). A funder
    listed several times on one paper (once per grant) counts once for that
    paper, so a source's count is its number of studies. A category total
    is the number of (study, funder) pairs in that category.
    """
    category_totals = Counter({category: 0 for category in CATEGORY_ORDER})
    source_counts_by_category = {category: Counter() for category in CATEGORY_ORDER}
    studies_by_category = Counter()
    studies_with_funding = 0
    studies_without_funding = 0

    for funding_source_str in funding_sources:
        sources = {
            source for source in (s.strip() for s in str(funding_source_str or '').split(';'))
            if source and source.lower() not in FUNDING_PLACEHOLDERS
        }
        if not sources:
            studies_without_funding += 1
            continue
        studies_with_funding += 1
        categories_in_study = set()
        for source in sources:
            source_category = classifications.get(source, 'Unknown')
            if source_category not in category_totals:
                source_category = 'Unknown'
            category_totals[source_category] += 1
            source_counts_by_category[source_category][source] += 1
            categories_in_study.add(source_category)
        studies_by_category.update(categories_in_study)

    summary = {
        'studiesWithFunding': studies_with_funding,
        'studiesWithoutFunding': studies_without_funding,
        'studiesByCategory': {category: studies_by_category[category] for category in CATEGORY_ORDER},
    }
    return category_totals, source_counts_by_category, summary
