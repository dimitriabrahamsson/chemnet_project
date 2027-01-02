"""The studies behind one search, as a list to read or download.

A search page charts what a chemical's (funder's, institution's,
researcher's) studies have in common. This module lists the studies
themselves: title, year, journal, DOI link and their industry ties (see
``industry_ties.py``), so a reader can pick the papers to download and
review. The same rows go to the page (paged JSON) and to a CSV file.
"""
import csv
import io
import re
import zlib

from .derived_tables import split_authors, split_funders

# Which studies to list, by industry tie.
TIE_FILTERS = {
    'all': None,
    'any': ('both', 'funded', 'authored'),
    'funded': ('both', 'funded'),
    'authored': ('both', 'authored'),
    'both': ('both',),
    'none': ('neither',),
}

GROUP_LABELS = {
    'both': 'Industry funder and industry-affiliated author',
    'funded': 'Industry funder',
    'authored': 'Industry-affiliated author',
    'neither': 'No industry tie found',
}

SORTS = ('newest', 'oldest', 'title')

CSV_COLUMNS = (
    'Title', 'Year', 'Journal', 'DOI', 'Link', 'Industry tie', 'Industry funders',
    'Industry-affiliated organisations', 'Authors with industry affiliation', 'All funders',
    'Funding data available', 'Authors', 'Abstract',
)


def compress_abstracts(values):
    """Abstracts as zlib-compressed UTF-8 (about a third of the memory); missing ones as None."""
    return [
        zlib.compress(value.encode('utf-8', 'surrogatepass'), 6) if isinstance(value, str) and value else None
        for value in values
    ]


def abstract_text(value):
    """An abstract as text, whether stored compressed (the server's data) or as plain text."""
    if isinstance(value, (bytes, bytearray)):
        return zlib.decompress(value).decode('utf-8', 'surrogatepass')
    return value


def _text(value):
    if value is None or (isinstance(value, float) and value != value):
        return ''
    return re.sub(r'\s+', ' ', str(value)).strip()


def doi_link(doi, url=''):
    """A link to the paper: the DOI resolver when there is a DOI, else the stored URL."""
    doi = _text(doi)
    doi = re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*)', '', doi, flags=re.IGNORECASE)
    if doi:
        return f'https://doi.org/{doi}'
    url = _text(url)
    return url if url.startswith(('http://', 'https://')) else ''


def select(positions, groups, years, ties='all', sort='newest', titles=None):
    """``positions`` kept by the tie filter, each study once, in the asked order."""
    wanted = TIE_FILTERS.get(ties)
    kept = [p for p in dict.fromkeys(positions) if wanted is None or groups[p] in wanted]
    if sort == 'title' and titles is not None:
        kept.sort(key=lambda p: (_text(titles[p]).casefold(), p))
    elif sort == 'oldest':
        kept.sort(key=lambda p: (years[p] is None, years[p] or 0, p))
    else:
        kept.sort(key=lambda p: (-(years[p] or 0), p))
    return kept


def tie_counts(positions, groups):
    """How many of ``positions`` each tie filter keeps."""
    unique = list(dict.fromkeys(positions))
    return {
        key: len(unique) if wanted is None else sum(1 for p in unique if groups[p] in wanted)
        for key, wanted in TIE_FILTERS.items()
    }


def study_row(main, ties, position, with_abstract=False):
    """One study, as the page and the CSV show it."""
    row = main.iloc[position]
    found = ties.affiliations[position]
    affiliated_authors = []
    for organisation in found['organisations']:
        for author in organisation.get('authors') or []:
            if author not in affiliated_authors:
                affiliated_authors.append(author)
    study = {
        'title': _text(row.get('Title')) or 'Untitled study',
        'year': ties.years[position],
        'journal': _text(row.get('Journal')) or None,
        'doi': _text(row.get('DOI')) or None,
        'link': doi_link(row.get('DOI'), row.get('URL')) or None,
        'tie': ties.groups[position],
        'tie_label': GROUP_LABELS[ties.groups[position]],
        'industry_funders': list(ties.funders[position]),
        'organisations': [
            {'name': organisation['name'], 'type': organisation['type']} for organisation in found['organisations']
        ],
        'authors_with_industry': affiliated_authors if found['per_author'] else [],
        'funders': split_funders(row.get('Funding Sources')),
        'has_funding_data': ties.has_funding[position],
        'authors': [author for author in split_authors(_text(row.get('Authors'))) if author],
    }
    if with_abstract:
        study['abstract'] = _text(abstract_text(row.get('Abstract')))
    return study


def to_csv(studies):
    """CSV text (UTF-8 with BOM, so Excel shows accents) of ``study_row`` dicts."""
    buffer = io.StringIO()
    buffer.write('\ufeff')
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for study in studies:
        writer.writerow([
            study['title'],
            study['year'] or '',
            study['journal'] or '',
            study['doi'] or '',
            study['link'] or '',
            study['tie_label'],
            '; '.join(study['industry_funders']),
            '; '.join(organisation['name'] for organisation in study['organisations']),
            '; '.join(study['authors_with_industry']),
            '; '.join(study['funders']),
            'yes' if study['has_funding_data'] else 'no',
            '; '.join(study['authors']),
            study.get('abstract', ''),
        ])
    return buffer.getvalue()


def file_name(kind, name, ties):
    """A download name such as ``glyphosate-studies-industry-tied.csv``."""
    slug = re.sub(r'[^a-z0-9]+', '-', _text(name).casefold()).strip('-')[:60] or kind
    suffix = {
        'all': '', 'any': '-industry-tied', 'funded': '-industry-funded', 'authored': '-industry-authors',
        'both': '-industry-funded-and-authors', 'none': '-no-industry-tie',
    }.get(ties, '')
    return f'{slug}-studies{suffix}.csv'
