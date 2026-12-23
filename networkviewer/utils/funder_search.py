"""Name resolution and "Did you mean" suggestions for funder search.

A typed funder name is resolved in this order: exact name (case ignored), the
name it is shown under after spelling/duplicate merges (funder_aliases), and
the funder whose sourced profile lists it as an alias (e.g. Monsanto -> Bayer).
Suggestions prefer funders whose names contain every significant word typed,
ranked by how many studies they fund, then close spellings.
"""

import difflib
import re
from collections import Counter

from .funder_aliases import canonical_funder
from .funder_profiles import get_funder_profile

# Words that say little about which funder is meant.
_FILLER = frozenset({
    'the', 'of', 'and', 'for', 'in', 'on', 'de', 'du', 'des', 'la', 'le', '&',
    'inc', 'inc.', 'corp', 'corp.', 'corporation', 'company', 'co', 'co.', 'ltd', 'ltd.',
    'limited', 'llc', 'plc', 'gmbh', 'ag', 'sa', 's.a.', 'se', 'bv', 'b.v.', 'nv', 'n.v.',
})
_WORD = re.compile(r"[\w.&'’-]+", re.UNICODE)


def _words(text):
    return [w.strip(".'’-") for w in _WORD.findall(str(text or '').casefold())]


def significant_words(text):
    return [w for w in _words(text) if w and w not in _FILLER]


def count_funder_studies(funding_texts, placeholders=()):
    """Studies per funder name, counting a funder once per study."""
    skip = {p.casefold() for p in placeholders}
    counts = Counter()
    for text in funding_texts:
        if not isinstance(text, str):
            continue
        names = {part.strip() for part in text.split(';') if part.strip()}
        counts.update(name for name in names if name.casefold() not in skip)
    return counts


def resolve_funder_name(query, lookup):
    """Return the funder name a search should use, or the trimmed query when
    nothing matches. ``lookup`` maps lower-cased names to shown names."""
    text = str(query or '').strip()
    if not text:
        return text
    for candidate in (text, canonical_funder(text)):
        found = lookup.get(str(candidate).strip().lower())
        if found:
            return found
    profile = get_funder_profile(text)
    if profile:
        found = lookup.get(profile['funder'].strip().lower())
        if found:
            return found
    return text


def suggest_funders(query, lookup, study_counts, n=5):
    """Up to ``n`` funder names the user probably meant."""
    words = significant_words(query)
    query_text = str(query or '').strip().lower()
    suggestions = []

    def add(name):
        if name and name not in suggestions and name.lower() != query_text:
            suggestions.append(name)

    canonical = lookup.get(str(canonical_funder(query)).strip().lower())
    add(canonical)

    containing = []
    if words:
        containing = [
            name for name in lookup.values()
            if all(word in set(_words(name)) or word in name.casefold() for word in words)
        ]
        containing.sort(key=lambda name: (-study_counts.get(name, 0), len(name)))
        for name in containing:
            if len(suggestions) >= n:
                break
            add(name)

    # Close spellings only when no funder contains the words typed: otherwise
    # they add noise such as other "... Corporation" names.
    if not containing and len(suggestions) < n:
        close = difflib.get_close_matches(query_text, list(lookup.keys()), n=n * 3, cutoff=0.6)
        close = sorted((lookup[key] for key in close), key=lambda name: -study_counts.get(name, 0))
        for name in close:
            if len(suggestions) >= n:
                break
            add(name)
    return suggestions[:n]
