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
* ``comparing_researchers``: one row per researcher and affiliation with
  ``Researcher``, ``Affiliation``, ``Companies`` and ``Papers`` (positions of
  their studies in ``main``). Collaborators are worked out from ``Papers``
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
from collections import defaultdict

import pandas as pd

from .chemical_matching import parse_chemical_cell
from .funding_stats import FUNDING_PLACEHOLDERS

NO_INCHIKEY = 'Error'
NOT_FOUND = 'Not Found'  # what the old chem_per_row.csv used for "no InChIKey"
UNKNOWN = 'Unknown'


def _text(value):
    return value if isinstance(value, str) else ''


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


def _author_affiliation_pairs(authors, affiliations):
    """Pair authors with affiliations by position, as the old builder did."""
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


def build_comparing_researchers(main, studies=None, is_country=None):
    studies = studies or _studies(main, is_country)
    funders, _, authors, affiliations = studies
    companies = defaultdict(dict)
    papers = defaultdict(list)
    for position, (study_funders, study_authors, study_affiliations) in enumerate(
        zip(funders, authors, affiliations)
    ):
        labelled = _labelled(study_funders)
        for pair in _ordered(_author_affiliation_pairs(study_authors, study_affiliations)):
            if not pair[0]:
                continue
            papers[pair].append(position)
            for item in labelled:
                companies[pair].setdefault(item, None)
    rows = [
        {'Researcher': name, 'Affiliation': affiliation, 'Companies': list(companies[(name, affiliation)]),
         'Papers': positions}
        for (name, affiliation), positions in papers.items()
    ]
    return pd.DataFrame(rows, columns=['Researcher', 'Affiliation', 'Companies', 'Papers'])


def collaborators(main, researcher, positions, is_country=None):
    """Co-authors of ``researcher`` on the studies at ``positions``.

    Returns ``[{'Researcher', 'Affiliation', 'Category'}, ...]``, each
    co-author and affiliation once. The category is left ``Unknown``; the
    graph and connection views classify the affiliation when they show it.
    """
    me = str(researcher or '').strip().lower()
    seen, result = set(), []
    for position in positions:
        row = main.iloc[position]
        pairs = _author_affiliation_pairs(
            split_authors(row['Authors']), split_affiliations(row['Affiliations'], is_country)
        )
        for name, affiliation in pairs:
            key = (name.lower(), affiliation)
            if not name or name.lower() == me or key in seen:
                continue
            seen.add(key)
            result.append({'Researcher': name, 'Affiliation': affiliation, 'Category': UNKNOWN})
    return result


def with_collaborators(main, matches, is_country=None):
    """``matches`` (rows of comparing_researchers) with a Collaborators column
    in place of ``Papers``."""
    matches = matches.copy()
    matches['Collaborators'] = [
        collaborators(main, name, positions, is_country)
        for name, positions in zip(matches['Researcher'], matches['Papers'])
    ]
    return matches.drop(columns=['Papers'])


def build_company_assoc(main, studies=None, is_country=None, universities_of=None, countries_of=None):
    studies = studies or _studies(main, is_country)
    funders, chemicals, authors, affiliations = studies
    affs = defaultdict(dict)
    chems = defaultdict(dict)
    researchers = defaultdict(list)
    researcher_affs = defaultdict(list)
    for study_funders, (items, _), study_authors, study_affiliations in zip(
        funders, chemicals, authors, affiliations
    ):
        if not study_funders:
            continue
        pairs = _author_affiliation_pairs(study_authors, study_affiliations)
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


def build_all(main, is_country=None, universities_of=None, countries_of=None):
    """All four tables, parsing each study once."""
    studies = _studies(main, is_country)
    return {
        'chem_per_row': build_chem_per_row(main, studies),
        'comparing_unis': build_comparing_unis(main, studies),
        'comparing_researchers': build_comparing_researchers(main, studies),
        'company_assoc': build_company_assoc(
            main, studies, universities_of=universities_of, countries_of=countries_of
        ),
    }
