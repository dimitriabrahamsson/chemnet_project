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
    # Letters only: "TiO2" is spelled out by "titanium dioxide".
    s = [c.lower() for c in s if c.isalpha()]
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


_LOCANT_RE = re.compile(r'^(?:\d+(?:,\d+)*-|(?:o|m|p|ortho|meta|para|cis|trans)-)')


def _strip_locant(name):
    return _LOCANT_RE.sub('', name)


def _name_cluster(name):
    return re.sub(r'[\s\-]+|s$', '', name)


def _clusters(longs, names, skeleton, normal=lambda name: name):
    """Group full names of one compound: same spelling but for spaces,
    hyphens or a plural s, or the same InChIKey but for the protonation
    letter ("perfluorooctanoic acid" / "perfluorooctanoate")."""
    parent = {}

    def find(item):
        while parent.setdefault(item, item) != item:
            item = parent[item]
        return item

    for long_form in longs:
        base = normal(long_form)
        tags = ['name:' + _name_cluster(base)]
        known = _known(base, names)
        if known and known in skeleton:
            tags.append('key:' + skeleton[known])
        for tag in tags:
            a, b = find(long_form), find(tag)
            if a != b:
                parent[a] = b
    clusters = defaultdict(Counter)
    for long_form, count in longs.items():
        clusters[find(long_form)][long_form] += count
    return list(clusters.values())


def choose(definitions, names, skeleton, spellings):
    by_short = defaultdict(Counter)
    for (short, long_form), count in definitions.items():
        by_short[short][long_form] += count
    chosen = {}
    review = []
    for short, longs in by_short.items():
        total = sum(longs.values())
        clusters = _clusters(longs, names, skeleton)
        # The most used meaning that is a chemical ("PCE": tetrachloroethene,
        # not power conversion efficiency); the shares below decide.
        chemical = [c for c in clusters if any(_known(name, names) for name in c)]
        members = max(chemical or clusters, key=lambda c: sum(c.values()))
        count = sum(members.values())
        # Show the full name the papers use most, among the chemical names.
        candidates = [name for name in members if _known(name, names)]
        long_form = (max(candidates, key=lambda name: (names[_known(name, names)], members[name]))
                     if candidates else members.most_common(1)[0][0])
        # "DCB" defined as 1,4- and as 1,2-dichlorobenzene: together they
        # mean dichlorobenzene, when the data has that name.
        if count / total < MIN_SHARE:
            isomers = max(_clusters(longs, names, {}, _strip_locant), key=lambda c: sum(c.values()))
            general = _strip_locant(isomers.most_common(1)[0][0])
            if sum(isomers.values()) > count and _known(general, names):
                members, count, long_form = isomers, sum(isomers.values()), general
        long_known = _known(long_form, names) is not None
        short_known = _known(short, names) is not None
        share = count / total
        # Share among the definitions that name a chemical: "PCE" is power
        # conversion efficiency in solar-cell papers, tetrachloroethene in
        # the rest. Used only when the text mining gave the acronym the
        # full name's own InChIKey.
        chemical_total = sum(n for name, n in longs.items() if _known(name, names) or name in members)
        same_key = (short_known and long_known
                    and skeleton.get(_known(short, names), 'a')[:14] == skeleton.get(_known(long_form, names), 'b')[:14])
        share_ok = share >= MIN_SHARE or (same_key and count / chemical_total >= MIN_SHARE)
        # The full name must be a chemical the text mining found, so
        # "antibiotic resistance genes (ARGs)" stays out. Element symbols
        # ("Mo", "Pu") are never taken as acronyms of something else.
        keep = (count >= MIN_COUNT and share_ok and long_known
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
            full = _known(long_form, names)
            chosen[short] = {'full': full, 'acronym': spellings[short].most_common(1)[0][0], 'definitions': count}
    # "1,4-DCB" is 1,4-dichlorobenzene when "DCB" is dichlorobenzene.
    for short, entry in list(chosen.items()):
        for name in names:
            if not name.endswith(short) or name == short:
                continue
            prefix = name[:-len(short)]
            if not _LOCANT_RE.fullmatch(prefix) or name in chosen:
                continue
            full = _known(prefix + _strip_locant(entry['full']), names)
            if full:
                chosen[name] = {'full': full, 'acronym': prefix + entry['acronym'], 'definitions': entry['definitions']}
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
