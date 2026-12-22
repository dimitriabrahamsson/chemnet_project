"""Match what a visitor types against researcher names stored as "Last, First".

Visitors type names either way round ("Dimitri Abrahamsson" or
"Abrahamsson, Dimitri") and often leave out middle initials, while the data
holds each author as "Last, First M.". A typed name matches a stored one
when the family names are equal and each typed given name is the start of
the stored given name in the same position ("Vladimir" matches
"Vladimir A."; "V. A." matches "Vladimir A."). Case and full stops are
ignored.
"""
import re

_DOTS = re.compile(r'[.\s]+')


def _given_names(text):
    return [part for part in _DOTS.split(text.casefold()) if part]


def _family(text):
    return ' '.join(text.casefold().replace('.', ' ').split())


def name_readings(query):
    """Possible (family name, given names) readings of a typed name."""
    query = ' '.join(str(query or '').split())
    if not query:
        return []
    if ',' in query:
        family, given = query.split(',', 1)
        return [(_family(family), _given_names(given))]
    words = query.split(' ')
    if len(words) == 1:
        return [(_family(words[0]), [])]
    # "First Middle Last", then "Last First Middle".
    return [
        (_family(words[-1]), _given_names(' '.join(words[:-1]))),
        (_family(words[0]), _given_names(' '.join(words[1:]))),
    ]


def matches_reading(stored, reading):
    family, given = reading
    if ',' not in stored:
        return False
    stored_family, stored_given = stored.split(',', 1)
    if _family(stored_family) != family:
        return False
    stored_parts = _given_names(stored_given)
    if len(given) > len(stored_parts):
        return False
    return all(part.startswith(typed) or typed.startswith(part) and len(part) == 1
               for typed, part in zip(given, stored_parts))


def matching_names(query, names):
    """Stored names that ``query`` refers to, in their original order."""
    readings = name_readings(query)
    if not readings:
        return []
    exact = [name for name in names if name.casefold() == ' '.join(str(query).split()).casefold()]
    if exact:
        return exact
    for reading in readings:
        found = [name for name in names if matches_reading(name, reading)]
        if found:
            return found
    return []


def as_stored_order(query):
    """'Dimitri Abrahamsson' -> 'Abrahamsson, Dimitri' (for suggestions)."""
    query = ' '.join(str(query or '').split())
    if ',' in query or ' ' not in query:
        return query
    first, _, last = query.rpartition(' ')
    return f'{last}, {first}'
