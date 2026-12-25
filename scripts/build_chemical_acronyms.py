"""Find each chemical's acronym from how abstracts define it.

Abstracts introduce acronyms as "perfluorooctanoic acid (PFOA)". This
script reads every abstract in main.csv, finds those definitions with the
Schwartz-Hearst rule (the acronym's letters appear, in order, in the words
before the bracket, the first letter starting a word), and keeps pairs where
the full name or the acronym is a chemical the text mining found.

An acronym is kept only when one full name clearly dominates its
definitions (``MIN_SHARE``), so "DBP" (dibutyl phthalate and disinfection
byproducts) is left out. The output, data/chemical_acronyms.json, maps
each acronym (lower case) to its full name and its usual spelling and is read at startup by
utils/chemical_synonyms.py, which merges the two names into one entry shown
as "Full name (ACRONYM)". Hand corrections go in ``ACRONYMS``,
``ACRONYM_BLOCKLIST`` and ``CLASS_DISPLAY`` there, not in the JSON.

Usage: python scripts/build_chemical_acronyms.py data/cache/main.csv
       [--review review.csv]
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from networkviewer.utils.chemical_matching import _INCHIKEY_RE, _SPELLING_ITEM_RE  # noqa: E402

OUTPUT = ROOT / 'data' / 'chemical_acronyms.json'

# A definition must be seen this many times, and the winning full name must
# hold this share of the acronym's definitions.
MIN_COUNT = 3
MIN_SHARE = 0.75

_DEFINITION_RE = re.compile(r'\(\s*([A-Za-z0-9][A-Za-z0-9\-,′\'αβγ]{1,11})\s*[);,]')
_TAG_RE = re.compile(r'<[^>]+>')
_WORD_RE = re.compile(r'[^\s]+')


def _clean(text):
    return re.sub(r'\s+', ' ', _TAG_RE.sub('', str(text or ''))).strip()


ELEMENT_SYMBOLS = frozenset(
    'h he li be b c n o f ne na mg al si p s cl ar k ca sc ti v cr mn fe co ni cu zn ga ge as se br '
    'kr rb sr y zr nb mo tc ru rh pd ag cd in sn sb te i xe cs ba la ce pr nd pm sm eu gd tb dy ho '
    'er tm yb lu hf ta w re os ir pt au hg tl pb bi po at rn fr ra ac th pa u np pu am cm bk cf es '
    'fm md no lr'.split()
) - {'no'}  # "NO" is nitric oxide far more often than nobelium.


def _compact(name):
    return re.sub(r'[\s\-]+', '', name)


def _is_acronym(short):
    letters = [c for c in short if c.isalpha()]
    if len(letters) < 2:
        return False
    # Needs a capital that is not only the first letter ("PFOA", "MeHg",
    # "nZVI"), and must not be an ordinary word ("Figure").
    capitals = sum(1 for c in short if c.isupper())
    return capitals >= 2 or (capitals == 1 and not short[0].isupper())


def _long_form(words, short):
    """Schwartz-Hearst: the shortest run of words ending at the bracket whose
    letters spell ``short`` in order, the first letter starting a word."""
    s = re.sub(r's$', '', short) if len(short) > 2 and short[-1] == 's' and short[-2].isupper() else short
    s = [c.lower() for c in s if c.isalnum()]
    if not s:
        return None
    max_words = min(len(s) + 5, len(s) * 2)
    window = words[-max_words:]
    text = ' '.join(window)
    si = len(s) - 1
    li = len(text) - 1
    while si >= 0:
        c = s[si]
        while li >= 0 and (text[li].lower() != c or (si == 0 and li > 0 and text[li - 1].isalnum())):
            li -= 1
        if li < 0:
            return None
        si -= 1
        li -= 1
    start = text.rfind(' ', 0, li + 1) + 1
    long_form = text[start:].strip(' ,;:-')
    if len(long_form) <= len(short) or len(long_form.split()) > len(s) + 3:
        return None
    return long_form


def find_definitions(abstracts):
    """``(definitions, spellings)``: ``{(acronym, full name): count}`` in
    lower case, and each acronym's spellings as written ("PFOA", "MeHg")."""
    counts = Counter()
    spellings = defaultdict(Counter)
    for abstract in abstracts:
        text = _clean(abstract)
        if '(' not in text:
            continue
        for match in _DEFINITION_RE.finditer(text):
            short = match.group(1).strip(",'")
            if not _is_acronym(short):
                continue
            before = text[:match.start()]
            # Only the current clause: stop at the previous bracket or sentence.
            before = re.split(r'[.;:()\[\]]\s', before)[-1]
            words = _WORD_RE.findall(before)
            if not words:
                continue
            long_form = _long_form(words, short)
            if long_form:
                counts[(short.lower(), long_form.lower())] += 1
                spellings[short.lower()][short] += 1
    return counts, spellings


def chemical_names(cells):
    """``(studies per name, name -> its usual InChIKey skeleton)``."""
    names = Counter()
    keys = defaultdict(Counter)
    for cell in cells:
        if not isinstance(cell, str):
            continue
        seen = set()
        for raw in cell.split(';'):
            raw = raw.strip()
            match = _SPELLING_ITEM_RE.match(raw)
            name = re.sub(r'\s+', ' ', (match.group(1) if match else raw).strip()).lower()
            key = (match.group(2).strip().upper() if match else '')
            if name:
                seen.add(name)
                if _INCHIKEY_RE.match(key):
                    keys[name][key[:25]] += 1
        names.update(seen)
    skeleton = {name: found.most_common(1)[0][0] for name, found in keys.items()}
    return names, skeleton


def _variants(name):
    yield name
    if name.endswith('s'):
        yield name[:-1]
    else:
        yield name + 's'


def _known(name, names):
    return next((v for v in _variants(name) if v in names), None)


def choose(definitions, names, skeleton, spellings):
    by_short = defaultdict(Counter)
    for (short, long_form), count in definitions.items():
        by_short[short][long_form] += count
    chosen = {}
    review = []
    for short, longs in by_short.items():
        total = sum(longs.values())
        # Full names of one compound count together: "perfluorooctanoic
        # acid" and "perfluorooctanoate", "trichloroethene" and
        # "trichloroethylene" (same InChIKey but for the protonation
        # letter), and spellings that
        # differ only in spaces, hyphens or a plural s.
        clusters = defaultdict(Counter)
        for long_form, count in longs.items():
            known = _known(long_form, names)
            if known and known in skeleton:
                cluster = 'key:' + skeleton[known]
            else:
                cluster = 'name:' + re.sub(r'[\s\-]+|s$', '', long_form)
            clusters[cluster][long_form] += count
        cluster, members = max(clusters.items(), key=lambda item: sum(item[1].values()))
        count = sum(members.values())
        # Show the full name the papers use most, among the chemical names.
        candidates = [name for name in members if _known(name, names)]
        long_form = (max(candidates, key=lambda name: (names[_known(name, names)], members[name]))
                     if candidates else members.most_common(1)[0][0])
        long_known = _known(long_form, names) is not None
        short_known = _known(short, names) is not None
        share = count / total
        # The full name must be a chemical the text mining found, so
        # "antibiotic resistance genes (ARGs)" stays out. Element symbols
        # ("Mo", "Pu") are never taken as acronyms of something else.
        keep = (count >= MIN_COUNT and share >= MIN_SHARE and long_known
                and _compact(short) not in ELEMENT_SYMBOLS)
        if short_known or long_known:
            review.append({
                'acronym': short, 'full_name': long_form, 'definitions': count,
                'share': round(share, 2), 'other_full_names': '; '.join(
                    f'{name} ({n})' for name, n in longs.most_common(5) if name not in members),
                'acronym_studies': max((names.get(v, 0) for v in _variants(short)), default=0),
                'full_name_studies': max((names.get(v, 0) for v in _variants(long_form)), default=0),
                'kept': keep,
            })
        if keep:
            chosen[short] = {'full': _known(long_form, names), 'acronym': spellings[short].most_common(1)[0][0]}
    review.sort(key=lambda row: -(row['acronym_studies'] + row['full_name_studies']))
    return chosen, review


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('main_csv')
    parser.add_argument('--review', help='also write every candidate pair to this CSV')
    args = parser.parse_args()
    table = pd.read_csv(args.main_csv, usecols=['Abstract', 'Chemicals with InChIKey'], low_memory=False)
    definitions, spellings = find_definitions(table['Abstract'].fillna(''))
    names, skeleton = chemical_names(table['Chemicals with InChIKey'])
    chosen, review = choose(definitions, names, skeleton, spellings)
    OUTPUT.write_text(json.dumps(dict(sorted(chosen.items())), indent=0, ensure_ascii=False) + '\n')
    print(f'{len(definitions):,} definitions, {len(chosen):,} acronyms kept -> {OUTPUT}')
    if args.review:
        with open(args.review, 'w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(review[0]))
            writer.writeheader()
            writer.writerows(review)


if __name__ == '__main__':
    main()
