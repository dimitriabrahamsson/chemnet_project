"""Find names the text mining took for chemicals that are not chemicals.

The chemical lists in main.csv hold some things that are not chemicals:
bacteria and other organisms ("Bifidobacterium", "Pseudonocardia
dioxanivorans CB1190"), cited authors ("Schwartz JD"), isotope ratios
("δ13C", "Δ(199)Hg"), chemical bonds ("C-Cl", "O-H") and numbers with units
("cis-DCE · m(-2)"). This script finds them with the rules below and writes
data/non_chemical_names.json (lower-case names), which
utils/chemical_groups.py reads at startup; parse_chemical_cell then drops them
everywhere on the site.

Only names that never came with an InChIKey are considered, and a rule that
looks at words (organisms, authors) only fires when the words are not used
in the name of any chemical that has a key, so "Steviol glycosides" or
"Black phosphorus" stay. Names to keep or drop by hand go in
``KEEP`` and ``DROP`` here.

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
}
KEEP = set()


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


def reason(name, keyed, words, common):
    lower = name.lower()
    if lower in KEEP or lower in keyed:
        return None
    if lower in DROP:
        return 'hand list'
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
    if MICROBE_GENUS.match(name) and name.split()[0].lower() not in words:
        return 'organism'
    binomial = BINOMIAL.match(name)
    if binomial:
        genus, epithet = binomial.group(1).lower(), binomial.group(2)
        if genus not in words and epithet not in words and LATIN_GENUS.search(genus) \
                and LATIN_EPITHET.search(epithet):
            return 'organism'
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('main_csv')
    parser.add_argument('--review', help='also write every dropped name with its reason to this CSV')
    args = parser.parse_args()
    table = pd.read_csv(args.main_csv, usecols=['Chemicals with InChIKey'], low_memory=False)
    studies, keyed = entries(table['Chemicals with InChIKey'])
    words = chemical_words(studies, keyed)
    # Names in 3+ studies: "PCB" in "Sheboygan PCB" is a chemical, not initials.
    common = {name.lower() for name, n in studies.items() if n >= 3}
    dropped = {}
    for name, count in studies.items():
        why = reason(name, keyed, words, common)
        if why:
            dropped.setdefault(name.lower(), [why, 0])[1] += count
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
