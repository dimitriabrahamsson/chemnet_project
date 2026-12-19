"""Lookup of studies by author name.

A study matches when the normalized name is a substring of the study's
normalized author list (lowercased, dashes turned into spaces, whitespace
collapsed), the same rule as before, served from a per-DataFrame index.
"""

import re

import pandas as pd

from .substring_index import count_studies_containing, rows_containing

_DASHES_RE = re.compile(r'[\u2010-\u2015-]')
_SPACES_RE = re.compile(r'\s+')


def normalize_author_text(text):
    if pd.isna(text):
        return ""
    text = str(text).lower()
    text = _DASHES_RE.sub(' ', text)
    return _SPACES_RE.sub(' ', text).strip()


def author_rows(df, target_name):
    """Rows of ``df`` whose author list contains ``target_name``."""
    return rows_containing(df, 'Authors', target_name, normalize=normalize_author_text)


def count_author_studies(df, target_name):
    """Distinct DOIs among rows whose author list contains ``target_name``."""
    return count_studies_containing(df, 'Authors', target_name, normalize=normalize_author_text)
