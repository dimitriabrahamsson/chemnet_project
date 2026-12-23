"""Record which data and code a running server is using.

The study tables are downloaded from shared links at start-up, with a local
cache as a fallback, and the links always point at the newest export. A
fingerprint of each table, plus the code and pipeline versions, makes it
possible to tell which version of the data a result came from.
"""

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from importlib import metadata

import pandas as pd

DATA_SOURCES = {}


def dataframe_fingerprint(df):
    """Short content hash of a DataFrame: same data, same fingerprint."""
    row_hashes = pd.util.hash_pandas_object(df, index=False).to_numpy()
    digest = hashlib.sha256(row_hashes.tobytes())
    digest.update('\x1f'.join(map(str, df.columns)).encode('utf-8'))
    return digest.hexdigest()[:16]


def record_data_source(name, url, origin, df):
    try:
        fingerprint = dataframe_fingerprint(df)
    except Exception:  # never let bookkeeping break start-up
        fingerprint = None
    DATA_SOURCES[name] = {
        'url': url,
        'loaded_from': origin,
        'loaded_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'rows': int(len(df)),
        'fingerprint': fingerprint,
    }


def file_fingerprint(path):
    try:
        with open(path, 'rb') as handle:
            return hashlib.sha256(handle.read()).hexdigest()[:16]
    except OSError:
        return None


def code_version(repo_dir):
    try:
        result = subprocess.run(
            ['git', '-C', str(repo_dir), 'rev-parse', 'HEAD'],
            capture_output=True, text=True, timeout=5, check=True,
        )
        return result.stdout.strip() or None
    except Exception:
        return None


def pipeline_version():
    """Installed chemnet-data-pipeline version and, for Git installs, its commit."""
    try:
        distribution = metadata.distribution('chemnet-data-pipeline')
    except metadata.PackageNotFoundError:
        return {'version': None, 'commit': None}
    commit = None
    try:
        direct_url = json.loads(distribution.read_text('direct_url.json') or '{}')
        commit = (direct_url.get('vcs_info') or {}).get('commit_id')
    except Exception:
        pass
    return {'version': distribution.version, 'commit': commit}


def journal_coverage(main):
    """One entry per journal in the study table: name, studies and years, largest first."""
    if 'Journal' not in main.columns or main.empty:
        return []
    years = pd.to_numeric(main['Year'], errors='coerce') if 'Year' in main.columns else None
    entries = []
    for name, positions in main.groupby('Journal', sort=False).indices.items():
        journal_years = years.iloc[positions].dropna() if years is not None else pd.Series(dtype=float)
        entries.append({
            'name': str(name),
            'studies': int(len(positions)),
            'first_year': int(journal_years.min()) if not journal_years.empty else None,
            'last_year': int(journal_years.max()) if not journal_years.empty else None,
        })
    entries.sort(key=lambda entry: (-entry['studies'], entry['name']))
    return entries
