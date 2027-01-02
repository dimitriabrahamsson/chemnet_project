"""Exact matching of chemicals against the 'Chemicals with InChIKey' column.

Each study's cell looks like ``"arsenic (Error); Fe (XEEYBQQBJWHFJM-UHFFFAOYSA-N)"``.
Matching with a plain substring search over that text overcounts badly: a short
name such as ``"e"`` or ``"sa"`` is found inside almost every cell, including
inside the InChIKeys themselves (every ``...-UHFFFAOYSA-N`` contains ``"sa"``).

These helpers split each cell into its entries once and match whole entries:
by InChIKey when the value is a valid InChIKey, otherwise by the full chemical
name, case-insensitively.
"""

import re
import weakref
from collections import Counter, defaultdict
from functools import lru_cache

import pandas as pd

from .chemical_groups import is_non_chemical
from .chemical_synonyms import (
    ACRONYM_SPELLINGS,
    ELEMENT_NAMES,
    acronym_display,
    canonical_entry,
    canonical_key,
    canonical_name,
    learn_chemical_synonyms,
)

CHEMICALS_COLUMN = 'Chemicals with InChIKey'
TOKENS_COLUMN = '_chemical_tokens'

_INCHIKEY_RE = re.compile(r'^[A-Z]{14}-[A-Z]{10}-[A-Z]$', re.IGNORECASE)
_ENTRY_RE = re.compile(r'^(.*)\s+\(([^()]*)\)\s*$')

# Elements, bare symbols and broad classes that appear in most environmental
# chemistry papers. They say little about what a funder or institution studies,
# so they can be hidden from "top chemicals" rankings.
GENERIC_CHEMICAL_TERMS = frozenset({
    'c', 'h', 'n', 'o', 's', 'p', 'e', 'fe', 'ca', 'na', 'k', 'mg', 'cl',
    'carbon', 'hydrogen', 'oxygen', 'nitrogen', 'sulfur', 'sulphur',
    'phosphorus', 'iron', 'calcium', 'sodium', 'potassium', 'magnesium',
    'chlorine', 'water', 'h2o', 'o2', 'n2', 'h2', 'oh', 'hydroxyl',
    'hydrocarbon', 'hydrocarbons', 'metal', 'metals', 'ion', 'ions',
    'salt', 'salts', 'acid', 'acids', 'organic', 'organics', 'mineral',
    'minerals', 'compound', 'compounds', 'chemical', 'chemicals',
    'nutrient', 'nutrients', 'electron', 'electrons', 'proton', 'protons',
    'co', 'argon', 'h+', 'oxide', 'oxides',
})


# Names the text mining matched to the wrong PubChem record. The value is the
# right InChIKey, or None where the name is ambiguous or has no single
# compound ("g-C3N4" was matched to hydrogen cyanide, "Arg" to aragonite,
# "PbS" can be lead sulfide or phosphate-buffered saline).
WRONG_KEYS = {
    'arg': 'ODKSFYDXXFIFQN-BYPYZUCNSA-N',      # L-arginine, not aragonite
    'dha': 'MBMBGCFOFBJSGT-KUBAVDMBSA-N',      # docosahexaenoic acid
    'fe0': 'XEEYBQQBJWHFJM-UHFFFAOYSA-N',      # iron (zero-valent)
    'zns': 'DRDVZXDWVBGGMH-UHFFFAOYSA-N',      # zinc sulfide
    'g-c3n4': None, 'mno': None, 'dma': None, 'mos': None, 'pas': None,
    'nico': None, 'pbs': None, 'pan': None, 'azo': None, 'ferric': None,
    'ferrous': None, 'keto': None,
}


def normalize_chemical_name(name):
    return re.sub(r'\s+', ' ', str(name or '').strip()).lower()


def is_valid_inchikey(value):
    return bool(value) and bool(_INCHIKEY_RE.match(str(value).strip()))


def is_generic_chemical(name):
    """True for elements and broad words ("Carbon (C)", "Oxygen", "CO").

    Display labels carry the symbol ("Carbon (C)"), which is dropped first.
    Bare "CO" is counted too: the text mining cannot tell carbon monoxide
    from cobalt or from "Co." in an address, and carbon monoxide written out
    is shown as "Carbon monoxide (CO)", which stays.
    """
    text = normalize_chemical_name(name)
    if text in GENERIC_CHEMICAL_TERMS:
        return True
    return re.sub(r'\s*\([^()]*\)$', '', text) in GENERIC_CHEMICAL_TERMS


def _parse_entries(cell):
    """``[(normalized_name, INCHIKEY or None), ...]`` as the cell writes them."""
    if cell is None or (not isinstance(cell, str) and pd.isna(cell)):
        return []
    entries = []
    for raw in str(cell).split(';'):
        raw = raw.strip()
        if not raw:
            continue
        match = _ENTRY_RE.match(raw)
        if match:
            name, key = match.group(1), match.group(2).strip()
        else:
            name, key = raw, ''
        name = normalize_chemical_name(name)
        if is_non_chemical(name):
            # "EPA" and similar words the text mining took for chemicals.
            continue
        key = key.upper() if is_valid_inchikey(key) else None
        if name in WRONG_KEYS:
            key = WRONG_KEYS[name]
        if name or key:
            entries.append((name, key))
    return entries


def parse_chemical_cell(cell):
    """Return ``[(normalized_name, INCHIKEY or None), ...]`` for one cell.

    Names that mean the same chemical or group ("pcb", "pcbs",
    "polychlorinated biphenyls") come back as one merged entry; see
    ``chemical_synonyms``.
    """
    entries = []
    for name, key in _parse_entries(cell):
        entry = canonical_entry(name, key) if name else (name, canonical_key(key))
        if entry not in entries:
            entries.append(entry)
    return entries


def learn_chemical_synonyms_from(cells):
    """Decide which chemical names to merge from every study's chemical list.

    Call once on the whole chemical column, after it is normalised and
    before ``add_chemical_tokens``.
    """
    counts = Counter()
    for cell in cells:
        counts.update(set(_parse_entries(cell)))
    learn_chemical_synonyms(counts)
    # Each merged name's usual key, so a search by name ("PFOA") also finds
    # studies that wrote another name of that compound.
    keys = defaultdict(Counter)
    for (name, key), count in counts.items():
        if name:
            canon, canon_key = canonical_entry(name, key)
            keys[canon][canon_key] += count
    _NAME_KEYS.clear()
    _NAME_KEYS.update({
        name: found.most_common(1)[0][0] for name, found in keys.items()
        if found.most_common(1)[0][0]
    })
    _ROW_INDEX_CACHE.clear()
    chemical_display_name.cache_clear()


# Merged name -> the key it is most often matched to (see above).
_NAME_KEYS = {}


def chemical_tokens(cell):
    """Set of lookup tokens for one cell: every full name and every valid key."""
    tokens = set()
    for name, key in parse_chemical_cell(cell):
        if name:
            tokens.add('name:' + name)
        if key:
            tokens.add('key:' + key)
    return frozenset(tokens)


def chemical_lookup_token(value):
    """Token for a chemical given either its InChIKey or its name."""
    if is_valid_inchikey(value):
        return 'key:' + canonical_key(str(value).strip().upper())
    return 'name:' + canonical_name(normalize_chemical_name(value))


def add_chemical_tokens(df):
    """Precompute the token column so later lookups skip re-parsing."""
    if CHEMICALS_COLUMN in df.columns:
        df[TOKENS_COLUMN] = df[CHEMICALS_COLUMN].map(chemical_tokens)
    return df


def _tokens_for(df):
    if TOKENS_COLUMN in df.columns:
        return df[TOKENS_COLUMN]
    if CHEMICALS_COLUMN not in df.columns:
        return pd.Series([frozenset()] * len(df), index=df.index)
    return df[CHEMICALS_COLUMN].map(chemical_tokens)


# Lower-case name -> the spelling papers use most often ("co2" -> "CO2").
# Chemical columns are lower-cased on load so lookups can compare plain
# strings; this keeps the published spelling for display.
_SPELLINGS = {}
_SPELLING_ITEM_RE = re.compile(r'^(.*?)\s*\(([^()]*)\)\s*$')
# Names that keep a lower-case first letter: locants and stereo prefixes
# (p-xylene, n-alkanes, α-HCH, cis-DCE, tert-butanol) and words such as pH.
_KEEP_LOWER_START = re.compile(
    r'^(?:[α-ωa-z](?:[-,\'′]|\d)|[a-z][A-Z]|(?:cis|trans|tert|sec|iso|neo|syn|anti|meso|ortho|meta|para|exo|endo)-)'
)


def register_chemical_spellings(cells):
    """Learn each chemical's published spelling from raw 'name (KEY)' cells."""
    counts = defaultdict(Counter)
    for cell in cells:
        if not isinstance(cell, str):
            continue
        for raw in cell.split(';'):
            raw = raw.strip()
            match = _SPELLING_ITEM_RE.match(raw)
            name = re.sub(r'\s+', ' ', (match.group(1) if match else raw).strip())
            if name:
                counts[name.lower()][name] += 1

    def score(item):
        spelling, count = item
        has_capital = spelling != spelling.lower()
        return (count, has_capital, spelling)

    _SPELLINGS.clear()
    _SPELLINGS.update({
        key: max(spellings.items(), key=score)[0] for key, spellings in counts.items()
    })
    chemical_display_name.cache_clear()


def _acronym_spelling(short):
    """How papers write an acronym: "pfoa" -> "PFOA", "pahs" -> "PAHs"."""
    if short in ELEMENT_NAMES:
        return short.capitalize()
    spelling = ACRONYM_SPELLINGS.get(short) or _SPELLINGS.get(short, short)
    if spelling == spelling.lower():
        spelling = spelling[:-1].upper() + 's' if len(spelling) > 3 and spelling.endswith('s') else spelling.upper()
    return spelling


@lru_cache(maxsize=None)
def chemical_display_name(name):
    """How a chemical name is shown: its published spelling, in sentence case.

    "co2" -> "CO2", "naphthenic acids" -> "Naphthenic acids",
    "p-xylene" stays "p-xylene" and "pH" stays "pH". A chemical with an
    acronym is shown as "Full name (ACRONYM)" whichever name it was given
    as: "pfoa" -> "Perfluorooctanoic acid (PFOA)".
    """
    text = re.sub(r'\s+', ' ', str(name or '')).strip()
    if not text:
        return text
    pair = acronym_display(text.lower())
    if pair:
        full, short = pair
        return f'{_sentence_case(_SPELLINGS.get(full, full))} ({_acronym_spelling(short)})'
    return _sentence_case(_SPELLINGS.get(text.lower(), text))


def _sentence_case(text):
    if text and text[0].islower() and not _KEEP_LOWER_START.match(text):
        text = text[0].upper() + text[1:]
    return text


def canonical_names_by_inchikey(df):
    """Map each InChIKey to the name most often used for it in ``df``.

    Several names can share one key (``"h"`` and ``"hydrogen"``). Using the
    most common name, with ties going to the longer and then alphabetically
    first name, gives a stable label instead of whichever was seen first.
    """
    if CHEMICALS_COLUMN not in df.columns:
        return {}
    counts = defaultdict(Counter)
    for cell in df[CHEMICALS_COLUMN]:
        for name, key in parse_chemical_cell(cell):
            if key and name:
                counts[key][name] += 1
    return {
        key: chemical_display_name(
            sorted(names.items(), key=lambda item: (-item[1], -len(item[0]), item[0]))[0][0]
        )
        for key, names in counts.items()
    }


# Index of token -> row positions, built once per DataFrame. Large funders
# have thousands of chemicals, and scanning every row for each one is slow.
_ROW_INDEX_CACHE = {}


def _row_index(df):
    cache_key = id(df)
    cached = _ROW_INDEX_CACHE.get(cache_key)
    if cached is not None and cached[0]() is df:
        return cached[1]
    index = defaultdict(list)
    for position, tokens in enumerate(_tokens_for(df)):
        for token in tokens:
            index[token].append(position)
    if len(_ROW_INDEX_CACHE) > 64:
        _ROW_INDEX_CACHE.clear()
    _ROW_INDEX_CACHE[cache_key] = (weakref.ref(df), index)
    return index


def _positions(df, value):
    """Row positions for a chemical: by key, or by name plus that name's key."""
    token = chemical_lookup_token(value)
    if token in ('name:', 'key:'):
        return []
    index = _row_index(df)
    positions = index.get(token, [])
    if token.startswith('name:'):
        key = _NAME_KEYS.get(token[len('name:'):])
        if key:
            positions = sorted(set(positions) | set(index.get('key:' + key, [])))
    return positions


def chemical_rows(df, value):
    """Rows of ``df`` that mention the chemical (InChIKey or name) exactly."""
    return df.iloc[_positions(df, value)]


def count_chemical_studies(df, value):
    """Distinct DOIs among rows that mention the chemical exactly."""
    from .substring_index import count_unique_dois

    positions = _positions(df, value)
    if not positions:
        return 0
    return count_unique_dois(df, positions)
