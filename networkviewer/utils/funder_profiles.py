"""Sourced track-record profiles for funders.

Profiles live in data/funder_profiles.json. Each one has a short summary and a
dated record of documented actions (court rulings, agency findings, internal
documents, peer-reviewed research), every entry with at least one source link.
Matching is by exact funder name, ignoring case and surrounding spaces, against
the profile's display name and its aliases.

A profile with "review": "description" is a short sourced description of who
the funder is; its track record has not been reviewed yet, so its empty record
means "not checked", not "nothing found".
"""

import json
import logging
import os

from django.conf import settings

logger = logging.getLogger(__name__)

PROFILES_FILE = os.path.join(settings.BASE_DIR, 'data', 'funder_profiles.json')

# Categories whose funders get a track-record section ("not yet reviewed" when
# no profile exists yet).
TRACK_RECORD_CATEGORIES = {'Company', 'Industry Nonprofit'}

_index = None


def _key(name):
    return ' '.join(str(name or '').split()).casefold()


def load_profiles(path=PROFILES_FILE):
    """Return {folded name: profile} for every name and alias in the file."""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        logger.warning("Could not load funder profiles from %s: %s", path, exc)
        return {}
    index = {}
    for profile in data.get('profiles', []):
        public = {k: v for k, v in profile.items() if k != 'aliases'}
        for name in [profile.get('funder')] + list(profile.get('aliases', [])):
            if name:
                index[_key(name)] = public
    return index


def get_funder_profile(name):
    global _index
    if _index is None:
        _index = load_profiles()
    return _index.get(_key(name))
