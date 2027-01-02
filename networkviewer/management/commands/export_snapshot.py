"""Save the chart pages' API answers as static JSON files for the frontend.

    python manage.py export_snapshot ../chemnet_project_frontend/public/snapshot

The Data Charts and Funding Table pages open with the same few API answers
for every visitor (funding by funder type, the top funders of each type, the
industry-share charts, industry ties, the funder families). Served from the
frontend's CDN as files, they show at once, even while this server is
starting up or busy, instead of after a round trip to Django (minutes after a
reload). The frontend reads /snapshot/<key>.json first and asks the API only
when a file is missing (src/services/snapshot.ts).

Run it after ``warm_data`` whenever main.csv or the code changes, then commit
the folder in the frontend repository. The file name for an API path is
``snapshot_key(path)``; the frontend computes the same key, so the two must
stay in step.
"""

import json
import os
import re
import shutil
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlsplit

from django.core.management.base import BaseCommand
from django.test import RequestFactory
from django.urls import resolve


def _fnv1a(text):
    """32-bit FNV-1a of the UTF-8 bytes, as 8 hex digits (same as snapshot.ts)."""
    value = 0x811C9DC5
    for byte in text.encode('utf-8'):
        value ^= byte
        value = (value * 0x01000193) & 0xFFFFFFFF
    return f'{value:08x}'


def snapshot_key(path):
    """File name (without .json) for an API path such as "funding-hierarchy/?category=company&top_n=20".

    The path is the unencoded text after /api/, exactly as the frontend writes it.
    """
    slug = re.sub(r'[^a-z0-9]+', '-', path.lower()).strip('-')[:60].rstrip('-')
    return f'{slug}-{_fnv1a(path)}'


CATEGORIES = ['government', 'university', 'foundation', 'company', 'industry nonprofit', 'unknown']


class Command(BaseCommand):
    help = "Write the chart pages' API answers to static JSON files (see the module docstring)."

    def add_arguments(self, parser):
        parser.add_argument('out_dir', help='folder to write, e.g. ../chemnet_project_frontend/public/snapshot')
        parser.add_argument('--no-studies', action='store_true',
                            help="skip the study lists behind each category's top funders")

    def handle(self, out_dir, no_studies=False, **options):
        self.factory = RequestFactory()
        tmp_dir = f'{out_dir.rstrip("/")}.tmp'
        shutil.rmtree(tmp_dir, ignore_errors=True)
        os.makedirs(tmp_dir)
        self.out_dir = tmp_dir
        self.files = {}

        info = self.save('data-info/')
        self.save('funding-stats/')
        self.save('funding-hierarchy/')
        sources = []
        for category in CATEGORIES:
            answer = self.save(f'funding-hierarchy/?category={category}&top_n=20')
            sources += [row.get('name') for row in (answer or {}).get('drilldownData') or [] if row.get('name')]
        self.save('funding-insights/')
        self.save('industry-ties/')
        families = self.save('funder-families/') or {}
        for family in families.get('families') or []:
            self.save(f"funder-families/?family={family['id']}")
        if not no_studies:
            for source in dict.fromkeys(sources):
                self.save(f'funding-source-studies/?source={source}&limit=200', {'source': source, 'limit': '200'})

        manifest = {
            'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'code_commit': (info or {}).get('code_commit'),
            'studies': ((info or {}).get('studies') or {}).get('rows'),
            'files': self.files,
        }
        with open(os.path.join(tmp_dir, 'manifest.json'), 'w', encoding='utf-8') as handle:
            json.dump(manifest, handle, indent=1, sort_keys=True)

        # Swap the new folder in only when every file was written.
        shutil.rmtree(out_dir, ignore_errors=True)
        os.replace(tmp_dir, out_dir)
        size = sum(os.path.getsize(os.path.join(out_dir, name)) for name in os.listdir(out_dir))
        self.stdout.write(self.style.SUCCESS(
            f'Wrote {len(self.files)} files ({size / 1e6:.1f} MB) for {manifest["studies"]} studies to {out_dir}'
        ))

    def save(self, path, params=None):
        """GET /api/<path> through the view and write its JSON; returns the parsed answer (None if it failed).

        ``params`` overrides the query in ``path`` (for funder names holding "&" or "=").
        """
        split = urlsplit(path.split('?')[0] + '?' if params is not None else path)
        match = resolve(f'/api/{split.path}')
        request = self.factory.get(f'/api/{split.path}', params if params is not None else dict(parse_qsl(split.query)))
        response = match.func(request, *match.args, **match.kwargs)
        if hasattr(response, 'render'):
            response.render()
        if response.status_code != 200:
            self.stderr.write(f'  skipped {path}: HTTP {response.status_code}')
            return None
        answer = json.loads(response.content)
        if isinstance(answer, dict) and answer.get('success') is False:
            self.stderr.write(f'  skipped {path}: {answer.get("message") or answer.get("error")}')
            return answer
        key = snapshot_key(path)
        with open(os.path.join(self.out_dir, f'{key}.json'), 'w', encoding='utf-8') as handle:
            json.dump(answer, handle, separators=(',', ':'), ensure_ascii=False)
        self.files[path] = key
        return answer
