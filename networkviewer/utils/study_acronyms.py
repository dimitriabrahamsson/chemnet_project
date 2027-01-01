"""Merge an acronym into its full name inside the study that defines it.

A paper that writes "4-quinone methide (4-QM)" lists both "4-quinone
methide" and "4-QM" as chemicals, so its charts show the same compound
twice. ``scripts/build_chemical_acronyms.py`` merges acronyms site-wide, but
only those defined in at least three abstracts; most acronyms are defined
once, by the one paper that uses them. This module merges those inside the
study whose abstract defines them: the acronym entry is dropped when the
full name is also in that study's list.

Run on the normalised (lower-case) chemical column, before
``learn_chemical_synonyms_from``. Other studies keep the acronym as written.
"""
import re

from .chemical_matching import _ENTRY_RE, is_valid_inchikey
from .chemical_synonyms import ACRONYM_BLOCKLIST, ELEMENT_NAMES, _compact, acronym_pairs

# "(ACRONYM)" or "(ACRONYM;" / "(ACRONYM,".
_DEFINITION_RE = re.compile(r'\(\s*([^\s()]{2,20})\s*[);,]')


def _spells(short, full):
    """Loose check that ``short`` abbreviates ``full``.

    Its first letter or digit starts a word of the full name and every other
    one occurs in it ("4-OHBn-Val" for "N(4-hydroxybenzyl)valine", where the
    O and H of "hydroxy" come in another order than strict acronym rules
    want). The definition itself is already exact: "full name (ACRONYM)" in
    the abstract, with both names in the study's chemical list.
    """
    chars = [ch for ch in short.lower() if ch.isalnum()]
    if not chars or not re.search(r'(?<![a-z0-9])' + re.escape(chars[0]), full):
        return False
    return all(ch in full for ch in chars[1:])


def definitions(abstract, names):
    """``{acronym: full name}`` defined in the abstract, both among ``names`` (lower case)."""
    found = {}
    text = re.sub(r'\s+', ' ', str(abstract or '')).lower()
    by_length = sorted(names, key=len, reverse=True)
    for match in _DEFINITION_RE.finditer(text):
        short = match.group(1).strip(' -')
        if short not in names or short in found:
            continue
        before = text[:match.start()].rstrip()
        for full in by_length:
            if len(full) > len(short) and before.endswith(full) and _spells(short, full):
                found[short] = full
                break
    return found


def _entries(cell):
    out = []
    for raw in cell.split(';'):
        raw = raw.strip()
        if not raw:
            continue
        match = _ENTRY_RE.match(raw)
        name, key = (match.group(1).strip(), match.group(2).strip()) if match else (raw, '')
        out.append((raw, name, key if is_valid_inchikey(key) else ''))
    return out


def merge_cell(cell, abstract, known=None):
    """``cell`` without acronyms whose full name the same study lists too."""
    if not isinstance(cell, str) or '(' not in str(abstract or ''):
        return cell
    entries = _entries(cell)
    keys = {name: key for _, name, key in entries}
    found = definitions(abstract, keys)
    # Acronyms defined across many abstracts are merged site-wide by
    # chemical_synonyms; leave those to it so its counts stay whole.
    known = acronym_pairs() if known is None else known
    drop = set()
    for short, full in found.items():
        if short in ACRONYM_BLOCKLIST or short in ELEMENT_NAMES or short in known:
            continue
        key_short, key_full = keys[short], keys[full]
        # The acronym was looked up as another compound: keep both.
        if key_short and key_full and key_short[:14] != key_full[:14]:
            continue
        drop.add(short)
    if not drop:
        return cell
    # Other spellings of a dropped acronym in the same list ("4-OHBnVal").
    dropped = {_compact(short) for short in drop}
    kept_full = set(found[short] for short in drop)
    return '; '.join(raw for raw, name, _ in entries
                     if name not in drop and (name in kept_full or _compact(name) not in dropped))


def merge_study_acronyms(cells, abstracts):
    """``merge_cell`` over two aligned columns; returns a list."""
    known = acronym_pairs()
    return [merge_cell(cell, abstract, known) for cell, abstract in zip(cells, abstracts)]
