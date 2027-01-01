"""Build the site's main.csv from the chemical pipeline's yearly files.

Usage:
    python scripts/build_main_csv.py <pipeline folder> <output main.csv>
    python scripts/build_main_csv.py <pipeline folder> <output> --journals est crt

The pipeline folder holds <prefix><YEAR>_with_inchikeys_affil_fixed.csv for
each journal and year (see that folder's README and journals.py), e.g.
esandt_papers_2020_... for ES&T and crt_papers_2020_... for Chemical Research
in Toxicology. The output has the columns the backend reads, one row per
paper, with the journal's full name in ``Journal``. Only pandas is needed, so
this runs without the Django project.

Choices made here, so they are visible in one place:

* Every paper is kept, including those with no chemicals, so funder and
  university counts cover all of a funder's ES&T papers. (The earlier upload
  kept only papers with chemicals and also dropped 2015 papers whose DOIs
  still began "10.1021/es".)
* ``Affiliations`` is the pipeline's cleaned ``Affiliations Normalized``
  column, not the raw CrossRef text with stray line breaks.
* ``Year`` is the year of first publication, the year whose file the paper
  is in. The pipeline's ``Year`` column is the print year, which puts some
  December papers a year later (and some 2024 papers in 2025).
* HTML entities and tags (``&amp;``, ``<sub>``) are removed from titles and
  abstracts.
* A few abbreviations that PubChem resolves to the wrong compound are
  corrected (``CHEMICAL_KEY_OVERRIDES``).
* Funder names whose accented letters CrossRef stored as '?' ("f?r",
  "Funda??o") get their letters back where the dataset shows the right
  spelling (see ``funder_names.py``), and UTF-8 read as Latin-1
  ("ForskningsrÃ¥d") is decoded again.
"""
import argparse
import html
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from funder_names import FunderNameRepair, fix_mojibake  # noqa: E402

LAST_YEAR = 2024
NOT_FOUND = 'Not Found'

# Mirrors the pipeline's journals.py: file prefix and first year per journal.
# Journals added after ES&T start in 2014, when ACS began depositing funder
# data in CrossRef (ACS Omega's first volume is 2016; ES&T Letters' is 2014).
JOURNALS = {
    'est': ('Environmental Science & Technology', 'esandt_papers_', 2002),
    'crt': ('Chemical Research in Toxicology', 'crt_papers_', 2014),
    'jafc': ('Journal of Agricultural and Food Chemistry', 'jafc_papers_', 2014),
    'omega': ('ACS Omega', 'omega_papers_', 2016),
    'estl': ('Environmental Science & Technology Letters', 'estl_papers_', 2014),
    'ehp': ('Environmental Health Perspectives', 'ehp_papers_', 2014),
    # Added Jan 2027 from OpenAlex downloads (abstracts, article type, missing
    # funders); the pipeline keeps only articles and reviews for these.
    'esta': ('ACS ES&T Air', 'esta_papers_', 2024),
    'envau': ('ACS Environmental Au', 'envau_papers_', 2021),
    'este': ('ACS ES&T Engineering', 'este_papers_', 2021),
    'estw': ('ACS ES&T Water', 'estw_papers_', 2021),
    'ef': ('Energy & Fuels', 'ef_papers_', 2014),
    'iecr': ('Industrial & Engineering Chemistry Research', 'iecr_papers_', 2014),
    'acssce': ('ACS Sustainable Chemistry & Engineering', 'acssce_papers_', 2014),
}

OUTPUT_COLUMNS = [
    'DOI', 'Title', 'Authors', 'Affiliations', 'Funding Sources', 'Abstract',
    'Year', 'URL', 'Journal', 'Chemicals Mentioned', 'Chemicals with InChIKey',
]

# Name as extracted -> the InChIKey it should carry (NOT_FOUND = no compound).
# PubChem's name search ignores case and does not know ES&T abbreviations.
CHEMICAL_KEY_OVERRIDES = {
    'CO': 'UGFAIRIUMAVXCW-UHFFFAOYSA-N',   # carbon monoxide, not cobalt
    'TCE': 'XSTXAVWGXDQKEL-UHFFFAOYSA-N',  # trichloroethylene (was unresolved)
    'PAH': NOT_FOUND,  # polycyclic aromatic hydrocarbon, not p-aminohippuric acid
    'EPA': NOT_FOUND,  # mostly the US EPA, not eicosapentaenoic acid
    'DOC': NOT_FOUND,  # dissolved organic carbon, not deoxycorticosterone
    'DOM': NOT_FOUND,  # dissolved organic matter, not a phenethylamine drug
    'SOA': NOT_FOUND,  # secondary organic aerosol, not sucrose octaacetate
    'NOM': NOT_FOUND,  # natural organic matter
}

_TAG = re.compile(r'<[^>]+>')
_ITEM = re.compile(r'^(?P<name>.*?)\s*\((?P<key>[^()]*)\)$')


def clean_text(value):
    if not isinstance(value, str):
        return value
    text = html.unescape(_TAG.sub('', value))
    return re.sub(r'\s+', ' ', text).strip()


def fix_chemical_items(cell):
    """Apply CHEMICAL_KEY_OVERRIDES to a '; '-separated 'name (KEY)' list."""
    if not isinstance(cell, str) or cell.strip() in ('', 'No chemicals found'):
        return ''
    items = []
    for item in cell.split('; '):
        item = item.strip()
        match = _ITEM.match(item)
        if match and match.group('name') in CHEMICAL_KEY_OVERRIDES:
            item = f"{match.group('name')} ({CHEMICAL_KEY_OVERRIDES[match.group('name')]})"
        if item:
            items.append(item)
    return '; '.join(items)


_FOUNDATION = re.compile(r'^(?P<base>.+?)\s+(?:Fonden|Foundation|Fond|Stiftung|Fondation)$', re.I)
_LEGAL = re.compile(r'\b(?:A/S|AS|AB|AG|GmbH|Inc|Ltd|plc|Co|Company|Corporation|S\.?A)\.?$', re.I)


# Only companies whose same-named foundation is a separate funder; a general
# rule would also drop e.g. "Centers for Disease Control and Prevention" beside
# the "CDC Foundation".
_COMPANIES_WITH_OWN_FOUNDATION = {'novo nordisk', 'lundbeck', 'carlsberg', 'velux', 'villum'}


def _company_key(name):
    name = _LEGAL.sub('', name).strip(' ,.')
    name = re.sub(r'^(?:[A-Z]\.\s*)+', '', name)  # "H. Lundbeck" -> "Lundbeck"
    return name.casefold()


def drop_company_beside_own_foundation(cell):
    """OpenAlex often lists a company next to its foundation when only the
    foundation funded the work ("Novo Nordisk; Novo Nordisk Fonden",
    "H. Lundbeck A/S; Lundbeck Foundation"). Drop the company in that case."""
    if not isinstance(cell, str) or ';' not in cell:
        return cell
    names = [n.strip() for n in cell.split(';') if n.strip()]
    bases = {m.group('base').casefold() for m in map(_FOUNDATION.match, names) if m}
    if not bases:
        return cell
    bases &= _COMPANIES_WITH_OWN_FOUNDATION
    if not bases:
        return cell
    kept = [n for n in names if _FOUNDATION.match(n) or _company_key(n) not in bases]
    return '; '.join(kept)


def load_years(folder, journals=('est',)):
    frames = []
    for key in journals:
        name, prefix, first_year = JOURNALS[key]
        for year in range(first_year, LAST_YEAR + 1):
            path = Path(folder) / f'{prefix}{year}_with_inchikeys_affil_fixed.csv'
            if not path.exists():
                sys.exit(f'Missing {path.name}; refusing to write a partial main.csv.')
            frame = pd.read_csv(path, low_memory=False)
            frame['Year'] = year
            frame['Journal'] = name
            frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def build(folder, journals=('est',)):
    papers = load_years(folder, journals)
    if papers['DOI'].duplicated().any():
        dupes = papers.loc[papers['DOI'].duplicated(), 'DOI'].head().tolist()
        sys.exit(f'Duplicate DOIs across years or journals, e.g. {dupes}')

    if 'Affiliations Normalized' in papers.columns:
        papers['Affiliations'] = papers['Affiliations Normalized'].fillna(papers['Affiliations'])
    for column in ('Title', 'Abstract', 'Authors', 'Affiliations', 'Funding Sources'):
        papers[column] = papers[column].map(clean_text)
    papers['Authors'] = papers['Authors'].map(fix_mojibake)
    repair = FunderNameRepair(
        papers['Funding Sources'],
        reference_texts=pd.concat([papers['Affiliations'], papers['Authors'], papers['Title']]),
    )
    papers['Funding Sources'] = papers['Funding Sources'].map(repair.repair_cell)
    if 'Funding Source Origin' in papers.columns:
        from_openalex = papers['Funding Source Origin'].eq('openalex')
        papers.loc[from_openalex, 'Funding Sources'] = (
            papers.loc[from_openalex, 'Funding Sources'].map(drop_company_beside_own_foundation))

    papers['Chemicals with InChIKey'] = papers['Chemicals with InChIKey'].map(fix_chemical_items)
    papers['Chemicals Mentioned'] = papers['Chemicals Mentioned'].where(
        papers['Chemicals Mentioned'] != 'No chemicals found', ''
    )
    return papers[OUTPUT_COLUMNS]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('folder', help='Pipeline folder with the yearly files')
    parser.add_argument('output', help='Path of the main.csv to write')
    parser.add_argument('--journals', nargs='+', default=list(JOURNALS), choices=list(JOURNALS),
                        help='Journals to include (default: all of them)')
    args = parser.parse_args(argv)

    papers = build(args.folder, args.journals)
    papers.to_csv(args.output, index=False)
    with_chemicals = (papers['Chemicals with InChIKey'] != '').sum()
    print(f'Wrote {len(papers):,} papers ({with_chemicals:,} with chemicals), '
          f'{papers.Year.min()}-{papers.Year.max()}, to {args.output}')
    for journal, count in papers['Journal'].value_counts().items():
        print(f'  {journal}: {count:,}')


if __name__ == '__main__':
    main()
