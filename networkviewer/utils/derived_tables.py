"""Lookup tables built from the main study table when the server starts.

The site used to download four more CSVs from Box next to ``main.csv``
(``chem_per_row``, ``comparing_unis``, ``comparing_researchers`` and
``company_assoc``). They were made by scripts outside this repository, so a
new ``main.csv`` could not be put live without them, and they could drift out
of step with it. Everything they hold can be derived from ``main``, so they
are built here instead, in the same shapes the rest of the code expects:

* ``chem_per_row``: one row per chemical (per InChIKey, or per name when
  there is none) with ``inchikey``, ``chemical`` (its names) and ``company``
  (``"name [Category]"`` funders of its studies).
* ``comparing_unis``: one row per affiliation string with ``University``,
  ``Chemicals`` (``"name (KEY)"``) and ``Companies``.
* ``comparing_researchers``: one row per researcher (a person, told apart
  from others of the same name by ``researcher_identity``) with
  ``Researcher``, ``Affiliation``, ``Companies``, ``Papers`` (positions of
  their studies in ``main``) and more (``build_comparing_researchers``). Collaborators are worked out from ``Papers``
  only for the researcher being looked at (``with_collaborators``), because
  storing them for every researcher would take hundreds of megabytes.
* ``company_assoc``: one row per funder with ``Company``, ``Affiliations``,
  ``Chemicals``, ``Researchers``, ``Affs``, ``Universities`` and
  ``Countries``.

Funder categories are written as ``Unknown`` here; the caller relabels them
from ``company_classifications.json`` (``refresh_funder_categories``).

All functions take ``main`` after it has been normalized (lowercase text,
empty strings for missing values).
"""
import gzip
import os
import pickle
import re
from collections import defaultdict

import pandas as pd

from .chemical_matching import parse_chemical_cell
from .funding_stats import FUNDING_PLACEHOLDERS
from .researcher_identity import (
    assign_identities,
    clear_name_caches,
    load_orcids,
    occurrences,
    person_table,
    shared_affiliation_block,
)

NO_INCHIKEY = 'Error'
NOT_FOUND = 'Not Found'  # what the old chem_per_row.csv used for "no InChIKey"
UNKNOWN = 'Unknown'


def _text(value):
    return value if isinstance(value, str) else ''


RESEARCHER_COLUMNS = [
    'Person', 'Researcher', 'Names', 'ORCID', 'Affiliation', 'Affiliations', 'SharedAffiliations',
    'Companies', 'Papers', 'StudyCount', 'FirstYear', 'LastYear',
]

_LOOSE_COMMAS = re.compile(r'\s*,(?:\s*,)+')
_SPACE_BEFORE_COMMA = re.compile(r'\s+,')


def tidy_affiliation(text):
    """Collapse the empty fields some deposits leave (", , ,") and trim.

    An affiliation that is only punctuation (".") counts as missing.
    """
    text = _SPACE_BEFORE_COMMA.sub(',', _LOOSE_COMMAS.sub(',', _text(text)))
    text = ' '.join(text.split()).strip(' ,;')
    return text if any(ch.isalnum() for ch in text) else ''


def split_funders(cell):
    """Funders of one study, without placeholders, each once."""
    seen, funders = set(), []
    for part in _text(cell).split(';'):
        name = part.strip()
        key = name.lower()
        if not name or key in FUNDING_PLACEHOLDERS or key in seen:
            continue
        seen.add(key)
        funders.append(name)
    return funders


def split_authors(cell):
    """"last, first, last, first" -> ["last, first", ...] (as split_researchers)."""
    parts = [part.strip() for part in _text(cell).split(',')]
    names = []
    for i in range(0, len(parts) - 1, 2):
        last, first = parts[i], parts[i + 1]
        # A missing part ("glenn, , nelson") would otherwise give a researcher
        # called ", " who matches every study.
        names.append(f'{last}, {first}' if last and first else '')
    return names


def split_affiliations(cell, is_country=None):
    """One study's affiliations, one entry per author, split on " | ".

    Some deposits pack several affiliations into one entry separated by
    ";". Like the old builder, such an entry is split only when the text
    before a ";" ends in a country (``is_country``), so "Dept. of X; Univ. Y"
    is left whole.
    """
    entries = []
    for part in _text(cell).split('|'):
        part = part.strip()
        if not part or part.lower() == NOT_FOUND.lower():
            entries.append('')
            continue
        if ';' in part and is_country is not None:
            pieces = [piece.strip() for piece in part.split(';')]
            if any(is_country(piece.split(',')[-1].strip()) for piece in pieces[:-1]):
                entries.extend(piece for piece in pieces if piece)
                continue
        entries.append(part)
    return entries


def _labelled(funders):
    return [f'{name} [{UNKNOWN}]' for name in funders]


def _chemical_items(cell):
    """("name (KEY)" display strings, parsed entries) for one study."""
    entries = parse_chemical_cell(cell)
    items = [f"{name} ({key or NOT_FOUND})" for name, key in entries]
    return items, entries


def _studies(main, is_country=None):
    """Per study: funders, chemical items and entries, authors, affiliations."""
    funders = [split_funders(value) for value in main['Funding Sources']]
    chemicals = [_chemical_items(value) for value in main['Chemicals with InChIKey']]
    authors = [split_authors(value) for value in main['Authors']]
    affiliations = [split_affiliations(value, is_country) for value in main['Affiliations']]
    return funders, chemicals, authors, affiliations


def author_affiliations(main):
    """Per study, one affiliation entry per author, in author order.

    Unlike ``split_affiliations(..., is_country)``, an author's entry that
    lists several places ("Univ. A, China; Center B, China") stays whole,
    so entry i is still author i's. Splitting it moved every later author
    onto the previous author's address.
    """
    return [split_affiliations(value) for value in main['Affiliations']]


def _author_affiliation_pairs(authors, affiliations):
    """Pair authors with affiliations by position (see ``author_affiliations``)."""
    if len(affiliations) < len(authors):
        affiliations = affiliations + [''] * (len(authors) - len(affiliations))
    return list(zip(authors, affiliations[:len(authors)]))


def _ordered(values):
    return list(dict.fromkeys(values))


def build_chem_per_row(main, studies=None):
    studies = studies or _studies(main)
    funders, chemicals, _, _ = studies
    names = defaultdict(dict)
    companies = defaultdict(dict)
    for study_funders, (_, entries) in zip(funders, chemicals):
        labelled = _labelled(study_funders)
        for name, key in entries:
            group = key or f'name:{name}'
            names[group].setdefault(name, None)
            for item in labelled:
                companies[group].setdefault(item, None)
    rows = []
    for group, group_names in names.items():
        rows.append({
            'inchikey': NO_INCHIKEY if group.startswith('name:') else group,
            'chemical': list(group_names),
            'company': list(companies[group]),
        })
    return pd.DataFrame(rows, columns=['inchikey', 'chemical', 'company'])


def build_comparing_unis(main, studies=None, is_country=None):
    studies = studies or _studies(main, is_country)
    funders, chemicals, _, affiliations = studies
    chems = defaultdict(dict)
    companies = defaultdict(dict)
    for study_funders, (items, _), study_affiliations in zip(funders, chemicals, affiliations):
        labelled = _labelled(study_funders)
        for affiliation in _ordered(study_affiliations):
            if not affiliation:
                continue
            for item in items:
                chems[affiliation].setdefault(item, None)
            for item in labelled:
                companies[affiliation].setdefault(item, None)
    rows = [
        {'University': affiliation, 'Chemicals': list(chems[affiliation]), 'Companies': list(companies[affiliation])}
        for affiliation in chems.keys() | companies.keys()
    ]
    frame = pd.DataFrame(rows, columns=['University', 'Chemicals', 'Companies'])
    return frame.sort_values('University', kind='stable').reset_index(drop=True)


def merge_university_rows(matches, name):
    """Merge rows of comparing_unis into one row labelled ``name``.

    Keeps the first-seen order of chemicals and funders and drops repeats.
    Returns ``matches`` unchanged when it is empty.
    """
    if matches.empty:
        return matches
    chemicals, companies = {}, {}
    for items in matches['Chemicals']:
        chemicals.update(dict.fromkeys(items))
    for items in matches['Companies']:
        companies.update(dict.fromkeys(items))
    return pd.DataFrame([{'University': name, 'Chemicals': list(chemicals), 'Companies': list(companies)}])


def build_comparing_researchers(main, studies=None, is_country=None, orcids=None):
    """One row per researcher (person), not per name and address string.

    Author occurrences are grouped into people by ``researcher_identity``
    (ORCID iDs, shared co-authors and institutions). Columns:
    ``Researcher`` (display name), ``Names`` (every spelling used),
    ``ORCID``, ``Affiliation`` (their most used affiliation of their own),
    ``Affiliations`` (all of them, most used first), ``SharedAffiliations``
    (combined address blocks of papers that did not say which author was
    where), ``Companies``, ``Papers`` (positions in ``main``),
    ``StudyCount``, ``FirstYear`` and ``LastYear``. Rows are ordered by
    number of studies.
    """
    studies = studies or _studies(main, is_country)
    funders, _, authors, _ = studies
    affiliations = author_affiliations(main)
    if orcids is None:
        orcids = load_orcids()
    records = occurrences(main, authors, affiliations, orcids)
    assign_identities(records, authors)
    rows = person_table(records)
    clear_name_caches()
    for row in rows:
        companies = {}
        for position in row['Papers']:
            companies.update(dict.fromkeys(_labelled(funders[position])))
        row['Companies'] = list(companies)
        row['Affiliation'] = tidy_affiliation(row['Affiliation'])
        row['Affiliations'] = list(dict.fromkeys(tidy_affiliation(a) for a in row['Affiliations']))
        row['SharedAffiliations'] = list(dict.fromkeys(tidy_affiliation(a) for a in row['SharedAffiliations']))
    frame = pd.DataFrame(rows, columns=RESEARCHER_COLUMNS)
    frame = frame.sort_values(['StudyCount', 'Researcher'], ascending=[False, True], kind='stable')
    return frame.drop(columns=['Person']).reset_index(drop=True)


def collaborators(main, researcher, positions, is_country=None, names=()):
    """Co-authors of ``researcher`` on the studies at ``positions``.

    Returns ``[{'Researcher', 'Affiliation', 'Category'}, ...]``, each
    co-author and affiliation once, leaving out the researcher under any of
    their spellings (``names``). The category is left ``Unknown``; the
    graph and connection views classify the affiliation when they show it.
    A combined address block repeated for every author is not anyone's own
    affiliation, so co-authors on such papers get an empty one.
    """
    me = {str(name or '').strip().lower() for name in (researcher, *names)}
    seen, result = set(), []
    for position in positions:
        row = main.iloc[position]
        study_authors = split_authors(row['Authors'])
        study_affiliations = split_affiliations(row['Affiliations'])
        if shared_affiliation_block(study_authors, study_affiliations):
            study_affiliations = [''] * len(study_authors)
        for name, affiliation in _author_affiliation_pairs(study_authors, study_affiliations):
            affiliation = tidy_affiliation(affiliation)
            key = (name.lower(), affiliation)
            if not name or name.lower() in me or key in seen:
                continue
            seen.add(key)
            result.append({'Researcher': name, 'Affiliation': affiliation, 'Category': UNKNOWN})
    return result


def with_collaborators(main, matches, is_country=None):
    """``matches`` (rows of comparing_researchers) with a Collaborators column."""
    matches = matches.copy()
    names = matches['Names'] if 'Names' in matches.columns else [()] * len(matches)
    matches['Collaborators'] = [
        collaborators(main, name, positions, is_country, spellings)
        for name, positions, spellings in zip(matches['Researcher'], matches['Papers'], names)
    ]
    return matches


def build_company_assoc(main, studies=None, is_country=None, universities_of=None, countries_of=None):
    studies = studies or _studies(main, is_country)
    funders, chemicals, authors, affiliations = studies
    affs = defaultdict(dict)
    chems = defaultdict(dict)
    researchers = defaultdict(list)
    researcher_affs = defaultdict(list)
    for study_funders, (items, _), study_authors, study_affiliations, own in zip(
        funders, chemicals, authors, affiliations, author_affiliations(main)
    ):
        if not study_funders:
            continue
        pairs = _author_affiliation_pairs(study_authors, own)
        for funder in study_funders:
            for affiliation in study_affiliations:
                if affiliation:
                    affs[funder].setdefault(affiliation, None)
            for item in items:
                chems[funder].setdefault(item, None)
            for name, affiliation in pairs:
                if name:
                    researchers[funder].append(name)
                    researcher_affs[funder].append(affiliation)
    rows = []
    for funder in researchers.keys() | affs.keys() | chems.keys():
        funder_affs = list(affs[funder])
        rows.append({
            'Company': funder,
            'Affiliations': funder_affs,
            'Chemicals': list(chems[funder]),
            'Researchers': researchers[funder],
            'Affs': researcher_affs[funder],
            'Universities': universities_of(funder_affs) if universities_of else [],
            'Countries': countries_of(funder_affs) if countries_of else [],
        })
    columns = ['Company', 'Affiliations', 'Chemicals', 'Researchers', 'Affs', 'Universities', 'Countries']
    frame = pd.DataFrame(rows, columns=columns)
    return frame.sort_values('Company', kind='stable').reset_index(drop=True)


def build_all_cached(main, cache_path, key, **kwargs):
    """build_all, saved to cache_path and reused while `key` stays the same.

    Building the tables is most of the server's start-up time (minutes on
    80,000 studies). The key should change whenever the data or the code that
    shapes it changes; a stale or unreadable cache is simply rebuilt.
    """
    return cached_build(cache_path, key, lambda: build_all(main, **kwargs), share_strings=False)


def share_equal_strings(value, pool=None):
    """``value`` with every repeated string (in DataFrames, dicts, lists, tuples, sets) made one object."""
    if pool is None:
        pool = {}

    def share(item):
        if isinstance(item, str):
            return pool.setdefault(item, item)
        if isinstance(item, list):
            return [share(element) for element in item]
        if isinstance(item, tuple):
            return tuple(share(element) for element in item)
        if isinstance(item, (set, frozenset)):
            return item.__class__(share(element) for element in item)
        if isinstance(item, dict):
            return {share(k): share(v) for k, v in item.items()}
        if isinstance(item, pd.DataFrame):
            frame = item.copy(deep=False)
            for column in frame.columns:
                if frame[column].dtype == object:
                    frame[column] = [share(element) for element in frame[column].tolist()]
            return frame
        if isinstance(item, pd.Series):
            if item.dtype == object:
                return pd.Series([share(element) for element in item.tolist()], index=item.index, name=item.name)
            return item
        return item

    return share(value)


def cached_build(cache_path, key, build, share_strings=True):
    """``build()``, saved to cache_path (gzipped pickle) and reused while `key` stays the same.

    A dict is saved one entry at a time, so pickling never holds a record of
    every object at once (that record alone took hundreds of MB).
    """
    try:
        with gzip.open(cache_path, 'rb') as handle:
            header = pickle.load(handle)
            if isinstance(header, dict) and header.get('key') == key:
                if 'parts' in header:
                    return {name: pickle.load(handle) for name in header['parts']}
                return header['tables']
    except (OSError, EOFError, gzip.BadGzipFile, pickle.UnpicklingError, AttributeError, ImportError, TypeError, ValueError):
        pass
    tables = build()
    if share_strings:
        # Equal strings become one object before saving: pickle then stores and
        # loads each once, which roughly halves the memory the tables take.
        tables = share_equal_strings(tables)
    try:
        os.makedirs(os.path.dirname(cache_path) or '.', exist_ok=True)
        temporary = f'{cache_path}.{os.getpid()}.tmp'
        # Compressed: about a quarter of the size, for a few seconds more to load.
        with gzip.open(temporary, 'wb', compresslevel=1) as handle:
            if isinstance(tables, dict):
                pickle.dump({'key': key, 'parts': list(tables)}, handle, protocol=pickle.HIGHEST_PROTOCOL)
                for value in tables.values():
                    pickle.dump(value, handle, protocol=pickle.HIGHEST_PROTOCOL)
            else:
                pickle.dump({'key': key, 'tables': tables}, handle, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(temporary, cache_path)
    except OSError:
        pass  # caching is best-effort
    return tables


def build_all(main, is_country=None, universities_of=None, countries_of=None):
    """All four tables, parsing each study once.

    Each table's repeated strings are made one object as soon as it is built
    (share_equal_strings), so the next table is built with less in memory:
    manage.py warm_data must stay under PythonAnywhere's 3 GB per process.
    """
    studies = _studies(main, is_country)
    pool = {}
    tables = {}
    tables['chem_per_row'] = share_equal_strings(build_chem_per_row(main, studies), pool)
    tables['comparing_unis'] = share_equal_strings(build_comparing_unis(main, studies), pool)
    tables['comparing_researchers'] = share_equal_strings(build_comparing_researchers(main, studies), pool)
    tables['company_assoc'] = share_equal_strings(build_company_assoc(
        main, studies, universities_of=universities_of, countries_of=countries_of
    ), pool)
    return tables
