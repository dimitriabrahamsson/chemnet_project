"""Find names the text mining took for chemicals that are not chemicals.

The chemical lists in main.csv hold some things that are not chemicals:
bacteria and other organisms ("Bifidobacterium", "Pseudonocardia
dioxanivorans CB1190"), cited authors ("Schwartz JD"), isotope ratios
("δ13C", "Δ(199)Hg"), chemical bonds ("C-Cl", "O-H"), numbers with units
("cis-DCE · m(-2)"), pieces of reference lists ("Ballester F",
"Am J Obstet Gynecol 189(5)", "–411"), and names of models and projects
("RAIDAR-ICE model"). This script finds them with the rules below and writes
data/non_chemical_names.json (lower-case names), which
utils/chemical_groups.py reads at startup; parse_chemical_cell then drops them
everywhere on the site.

Only names that never came with an InChIKey are considered, and a rule that
looks at words (organisms, authors) only fires when the words are not used
in the name of any chemical that has a key, so "Steviol glycosides" or
"Black phosphorus" stay. Names to keep or drop by hand go in
``KEEP`` and ``DROP`` here.

Some "abstracts" in main.csv are whole web pages (letters and editorials
whose page text, author list and references were scraped); names found only
in those pages, and never in a chemical's name, are dropped too.

Usage: python scripts/find_non_chemicals.py data/cache/main.csv [--review review.csv]
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from networkviewer.utils.chemical_matching import _ENTRY_RE, is_valid_inchikey  # noqa: E402

OUTPUT = ROOT / 'data' / 'non_chemical_names.json'

ELEMENTS = set(
    'H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br '
    'Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho '
    'Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am'.split()
)
# Atoms that make a pair a bond ("C-Cl", "Fe-O"), not an alloy ("Pt-Rh").
BOND_ATOMS = {'C', 'H', 'O', 'N', 'S', 'P', 'F', 'Cl', 'Br', 'I', 'Si', 'B'}

# Isotope ratios and differences: "δ13C", "Δ(199)Hg", "delta(15)N",
# "Δδ37Cl", "δ15N-NO3", "ΔCO2". Not "δ-MnO2" (a mineral), "Δ9-THC" or
# "Δ3-carene" (names with a locant).
ISOTOPE_RATIO = re.compile(r'^(?:Δδ|δ|Δ|[Dd]elta)\s*(?:\(?\d{1,3}\)?\s*[A-Z]|(?=[A-Z]))')
BOND = re.compile(r'^([A-Z][a-z]?)\s*[-–=≡]\s*([A-Z][a-z]?)$')
UNITS = re.compile(r'[·•]\s*m\(?-|\b(?:m|g|kg|L|d|h|yr)\(-\d\)')
# A cited author: family name and initials ("Schwartz JD", "Nieuwenhuijsen MJ").
AUTHOR = re.compile(r'^([A-Z][a-z]+(?:[- ][A-Z][a-z]+)?) ([A-Z]{2,3})$')
ROMAN = {'II', 'III', 'IV', 'VI', 'VII', 'VIII', 'IX', 'XI', 'XII'}
# A cited author with one initial ("Ballester F", "Fernández-Somoano A"),
# accents allowed. One capital alone is also how natural products are
# numbered ("Asperporonin A", "Ochratoxins A"), so a family name that ends
# like a chemical counts only when the same list cites other authors.
_LOWER = 'a-zà-öø-ÿ'
AUTHOR_ONE_INITIAL = re.compile(rf"^([A-ZÀ-ÖØ-Þ][{_LOWER}]+(?:[-' ][A-ZÀ-ÖØ-Þ][{_LOWER}]+)?) ([A-Z]{{1,3}})$")
ROMAN_ONE = ROMAN | {'I', 'V', 'X'}
CHEMICAL_ENDING = re.compile(
    r'(?:in|ins|ine|ines|one|ones|ol|ols|oid|oids|ide|ides|ate|ates|ene|enes|al|als|ane|anes|yl|ic|'
    r'ose|oses|oside|osides|ase|ases|amide|acid|ium|on|ons)$'
)
# Reference lists and citations: "Gynecol 189(5)", "Environ.Res.2006",
# "Schwartz 1994", DOI and ORCID fragments, page furniture.
JOURNAL_WORDS = re.compile(
    r'\b(?:Gynecol|Obstet|Perinatol|Pediatr|Epidemiol|Perspect|Toxicol|Pharmacol|Occup|Environ|Geophys|'
    r'Lancet|JAMA|Crossref|Medline|PubMed|Scholar|Twitter|LinkedIn|WeChat|Reddit|e-Alerts|CODEN)\b'
)
CITATION = re.compile(
    r'^[A-Z][a-z]+ (?:19|20)\d\d$'            # Schwartz 1994
    r'|^[A-Z][a-z]+\.(?:[A-Z][a-z]*\.)*\d{4}$'  # Environ.Res.2006
    r'|\bacs\.[a-z]+\.\d|\bacsami\.|\d{4}-\d{4}-\d{4}-\d{3}[\dX]'  # DOI, ORCID
    r'|^\d{1,2}-[A-Z][a-z]{2}-\d{4}$'           # 1-Jan-2020
)
# Models, software, projects and cohorts: "the RAIDAR-ICE model",
# "QSARINS software", "ENRIECO project".
PROJECT_NOUN = (r'(?:model|models|project|projects|programme|program|software|cohort|consortium|consortia|'
                r'database|package|toolbox|campaign|mission|platform|code|algorithm)')
PROJECT_NAME = re.compile(r'^[A-Z][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)*$')
# Genus names of bacteria and fungi by their endings.
MICROBE_GENUS = re.compile(
    r'^[A-Z][a-z]*(?:bacterium|bacter|monas|coccus|coccoides|bacillus|clostridium|nocardia|myces|'
    r'spirillum|vibrio|bacteroides|spira)\b'
)
# Latin binomial: "Pseudomonas syringae", optionally with a strain code.
BINOMIAL = re.compile(r'^([A-Z][a-z]{3,}) ([a-z]{4,})(?:\s+\S+)*$')
LATIN_EPITHET = re.compile(r'(?:us|um|is|ae|ii|i|ans|ens|ata|ica|ensis|ilis|oides|ina|ea|ium|ella|a)$')
# Genus names end like Latin nouns; "Liquefied", "Alkyl" or "Molten" do not.
LATIN_GENUS = re.compile(r'(?:a|us|um|is|on|es|ax|er|ia|ium|ix|ys|ops|ia)$')

# Hand lists (lower case).
DROP = {
    'cb1190', 'js666', 'orm2', 'envi-carb', 'dehalogenate para-substituted chlorines', 'goldstein da',
    'enrieco', 'raidar-ice', 'perinatol',
}
# Names a rule would drop that are chemicals.
KEEP = {'metso', 'metso2', 'coona', 'rh b', 'sulfavant a', 'cinnamosim a'}


def entries(cells):
    """``(studies per name, names that came with a key)``, names as written."""
    studies = Counter()
    keyed = set()
    for cell in cells:
        if not isinstance(cell, str):
            continue
        seen = {}
        for item in cell.split(';'):
            item = item.strip()
            match = _ENTRY_RE.match(item)
            name, key = (match.group(1).strip(), match.group(2).strip()) if match else (item, '')
            if name:
                seen[name] = seen.get(name) or is_valid_inchikey(key)
        for name, has_key in seen.items():
            studies[name] += 1
            if has_key:
                keyed.add(name.lower())
    return studies, keyed


def chemical_words(studies, keyed):
    words = set()
    for name in studies:
        if name.lower() in keyed:
            words.update(re.findall(r'[a-z]{3,}', name.lower()))
    return words


def is_author_one_initial(name, keyed, words, common=frozenset()):
    """``'strong'``, ``'weak'`` (ends like a chemical) or None."""
    if name.lower() in keyed:
        return None
    match = AUTHOR_ONE_INITIAL.match(name)
    # "Sheboygan PCB": a common name after a place is a chemical, not initials.
    if not match or match.group(2) in ROMAN_ONE or (len(match.group(2)) > 1 and match.group(2).lower() in common):
        return None
    family = match.group(1)
    if set(re.findall(r'[a-zà-ÿ]{3,}', family.lower())) & words:
        return None
    if family in ELEMENTS or CHEMICAL_ENDING.search(family.lower()):
        return 'weak'
    return 'strong'


def reason(name, keyed, words, common):
    lower = name.lower()
    if lower in KEEP or lower in keyed:
        return None
    if lower in DROP:
        return 'hand list'
    if not re.search(r'[^\W\d_]', name):
        return 'number or punctuation'
    if JOURNAL_WORDS.search(name) or CITATION.search(name):
        return 'citation or web page text'
    if ISOTOPE_RATIO.match(name):
        return 'isotope ratio'
    bond = BOND.match(name)
    if bond and bond.group(1) in ELEMENTS and bond.group(2) in ELEMENTS and (
            bond.group(1) in BOND_ATOMS or bond.group(2) in BOND_ATOMS):
        return 'chemical bond'
    if UNITS.search(name):
        return 'number with units'
    author = AUTHOR.match(name)
    if author and author.group(2) not in ROMAN and author.group(2).lower() not in common \
            and not set(re.findall(r'[a-z]{3,}', author.group(1).lower())) & words:
        return 'author name'
    if is_author_one_initial(name, keyed, words, common) == 'strong':
        return 'author name'
    if MICROBE_GENUS.match(name) and name.split()[0].lower() not in words:
        return 'organism'
    binomial = BINOMIAL.match(name)
    if binomial:
        genus, epithet = binomial.group(1).lower(), binomial.group(2)
        if genus not in words and epithet not in words and LATIN_GENUS.search(genus) \
                and LATIN_EPITHET.search(epithet):
            return 'organism'
    return None


def is_web_page(abstract):
    """An "abstract" that is a scraped page: references, share buttons, or far too long."""
    text = str(abstract or '')
    return len(text) > 4000 or 'Google Scholar' in text or 'Crossref' in text


def context_reasons(cells, texts, keyed, words):
    """Drops that need the study: reference lists, web pages, models and projects."""
    found = {}
    in_page, in_other = Counter(), Counter()
    project_hits, project_seen = Counter(), Counter()
    for cell, text in zip(cells, texts):
        names = list(cell_names(cell))
        page = is_web_page(text)
        strong = sum(1 for name in names if is_author_one_initial(name, keyed, words) == 'strong')
        for name in names:
            lower = name.lower()
            if lower in keyed or lower in KEEP:
                continue
            (in_page if page else in_other)[name] += 1
            # Natural-product-like initials in a list that cites authors.
            if strong >= 2 and is_author_one_initial(name, keyed, words) == 'weak':
                found.setdefault(lower, 'author name')
            if PROJECT_NAME.match(name) and sum(ch.isupper() for ch in name) >= 2 and name in text:
                project_seen[name] += 1
                if re.search(re.escape(name) + r'\)?[ -]' + PROJECT_NOUN + r'\b', text):
                    project_hits[name] += 1
    for name, count in in_page.items():
        if not in_other[name] and not set(re.findall(r'[a-z]{3,}', name.lower())) & words:
            found.setdefault(name.lower(), 'only in a scraped web page')
    for name, hits in project_hits.items():
        if hits * 2 >= project_seen[name]:
            found.setdefault(name.lower(), 'model or project name')
    return found


def cell_names(cell):
    if not isinstance(cell, str):
        return
    seen = set()
    for item in cell.split(';'):
        item = item.strip()
        match = _ENTRY_RE.match(item)
        name = match.group(1).strip() if match else item
        if name and name not in seen:
            seen.add(name)
            yield name


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('main_csv')
    parser.add_argument('--review', help='also write every dropped name with its reason to this CSV')
    args = parser.parse_args()
    table = pd.read_csv(args.main_csv, usecols=lambda c: c in ('Chemicals with InChIKey', 'Title', 'Abstract'),
                        low_memory=False)
    studies, keyed = entries(table['Chemicals with InChIKey'])
    words = chemical_words(studies, keyed)
    # Names in 3+ studies: "PCB" in "Sheboygan PCB" is a chemical, not initials.
    common = {name.lower() for name, n in studies.items() if n >= 3}
    dropped = {}
    for name, count in studies.items():
        why = reason(name, keyed, words, common)
        if why:
            dropped.setdefault(name.lower(), [why, 0])[1] += count
    texts = (table.get('Title', pd.Series('', index=table.index)).fillna('').astype(str) + ' . '
             + table.get('Abstract', pd.Series('', index=table.index)).fillna('').astype(str))
    by_lower = Counter()
    for name, count in studies.items():
        by_lower[name.lower()] += count
    for lower, why in context_reasons(table['Chemicals with InChIKey'], texts, keyed, words).items():
        if lower not in dropped:
            dropped[lower] = [why, by_lower[lower]]
    OUTPUT.write_text(json.dumps(sorted(dropped), indent=0, ensure_ascii=False) + '\n')
    print(f'{len(dropped):,} names dropped ({sum(n for _, n in dropped.values()):,} mentions) -> {OUTPUT}')
    for why, n in Counter(why for why, _ in dropped.values()).most_common():
        print(f'  {why}: {n:,}')
    if args.review:
        with open(args.review, 'w', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(['name', 'reason', 'studies'])
            for name, (why, count) in sorted(dropped.items(), key=lambda item: (item[1][0], -item[1][1])):
                writer.writerow([name, why, count])


if __name__ == '__main__':
    main()
