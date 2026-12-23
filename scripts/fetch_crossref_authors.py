"""Fetch ES&T author lists, with ORCID iDs, from CrossRef.

Usage:
    python scripts/fetch_crossref_authors.py <output.csv.gz> [--raw <folder>]

Writes one row per author with an ORCID iD on every Environmental Science &
Technology paper published 2002-2024: ``DOI``, ``Position`` (0-based, in
CrossRef's author order, which is the order of ``Authors`` in main.csv),
``Family``, ``Given`` and ``ORCID`` (the bare 0000-0000-0000-0000 iD).
Authors without an iD are left out to keep the file small. The site reads it
to tell apart different researchers who share a name
(``networkviewer/utils/researcher_identity.py``).

Only the standard library is needed. CrossRef's public API is paged with a
cursor, 1,000 works a request, so a full run is about 40 requests.
"""
import argparse
import csv
import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ISSN = '0013-936X'
FIRST_YEAR = 2002
LAST_YEAR = 2024
API = f'https://api.crossref.org/journals/{ISSN}/works'
USER_AGENT = 'chemical-funding-atlas/1.0 (https://github.com/dimitriabrahamsson/chemnet_project)'


def _get(url, attempts=8):
    for attempt in range(attempts):
        request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.loads(response.read().decode('utf-8'))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            wait = 2 ** attempt
            print(f'  {error}; retrying in {wait}s', flush=True)
            time.sleep(wait)
    raise RuntimeError(f'CrossRef did not answer: {url}')


def bare_orcid(value):
    value = (value or '').strip().rstrip('/')
    return value.rsplit('/', 1)[-1] if value else ''


def works(raw_folder=None):
    cursor = '*'
    page = 0
    while True:
        params = {
            'filter': f'from-pub-date:{FIRST_YEAR}-01-01,until-pub-date:{LAST_YEAR}-12-31',
            'select': 'DOI,author',
            'rows': 1000,
            'cursor': cursor,
        }
        data = _get(f'{API}?{urllib.parse.urlencode(params)}')
        items = data['message']['items']
        if raw_folder:
            Path(raw_folder, f'page_{page:03d}.json').write_text(json.dumps(items))
        if not items:
            return
        yield from items
        cursor = data['message']['next-cursor']
        page += 1
        print(f'  page {page}: {len(items)} works', flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('output')
    parser.add_argument('--raw', help='Also keep the raw CrossRef pages here')
    args = parser.parse_args(argv)

    rows = 0
    with gzip.open(args.output, 'wt', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(['DOI', 'Position', 'Family', 'Given', 'ORCID'])
        for work in works(args.raw):
            people = [a for a in work.get('author', []) if a.get('family') or a.get('given')]
            for position, author in enumerate(people):
                if not author.get('ORCID'):
                    continue
                writer.writerow([
                    work['DOI'].lower(), position, author.get('family', ''),
                    author.get('given', ''), bare_orcid(author.get('ORCID')),
                ])
                rows += 1
    print(f'Wrote {rows:,} authors with ORCID iDs to {args.output}')


if __name__ == '__main__':
    main()
