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

import pandas as pd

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
})


def normalize_chemical_name(name):
    return re.sub(r'\s+', ' ', str(name or '').strip()).lower()


def is_valid_inchikey(value):
    return bool(value) and bool(_INCHIKEY_RE.match(str(value).strip()))


def is_generic_chemical(name):
    return normalize_chemical_name(name) in GENERIC_CHEMICAL_TERMS


def parse_chemical_cell(cell):
    """Return ``[(normalized_name, INCHIKEY or None), ...]`` for one cell."""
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
        key = key.upper() if is_valid_inchikey(key) else None
        if name or key:
            entries.append((name, key))
    return entries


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
        return 'key:' + str(value).strip().upper()
    return 'name:' + normalize_chemical_name(value)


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
        key: sorted(names.items(), key=lambda item: (-item[1], -len(item[0]), item[0]))[0][0]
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


def chemical_rows(df, value):
    """Rows of ``df`` that mention the chemical (InChIKey or name) exactly."""
    token = chemical_lookup_token(value)
    if token in ('name:', 'key:'):
        return df.iloc[0:0]
    return df.iloc[_row_index(df).get(token, [])]


def count_chemical_studies(df, value):
    """Distinct DOIs among rows that mention the chemical exactly."""
    from .substring_index import count_unique_dois

    token = chemical_lookup_token(value)
    if token in ('name:', 'key:'):
        return 0
    return count_unique_dois(df, _row_index(df).get(token, []))
