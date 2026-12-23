#!/usr/bin/env python3
"""Look up PubChem identifiers for the site's chemicals, by InChIKey.

Builds data/chemical_identifiers.json for the chemical facts panel: PubChem
CID, title, molecular formula and weight, IUPAC name, SMILES, CAS number and
EPA CompTox DTXSID (the last two picked from PubChem's synonyms).

Standard library only, so it runs with any Python 3.8+:

    python3 fetch_chemical_identifiers.py chemical_inchikeys.txt chemical_identifiers.json

The input has one InChIKey per line (anything after a tab is ignored). The
run can be stopped and started again: finished lookups are kept in
<output>.partial.jsonl. PubChem allows 5 requests a second; this stays under
that and backs off when PubChem says it is busy.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = 'https://pubchem.ncbi.nlm.nih.gov/rest/pug'
PROPERTIES = 'Title,MolecularFormula,MolecularWeight,IUPACName,SMILES'
PAUSE = 0.25
BATCH = 100
CAS_RE = re.compile(r'^\d{2,7}-\d{2}-\d$')
DTXSID_RE = re.compile(r'^DTXSID\d+$')

_last = [0.0]


def _request(url, data=None):
    """GET (or POST form data) with pacing and retries; None on 404."""
    for attempt in range(8):
        wait = PAUSE - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        body = urllib.parse.urlencode(data).encode() if data else None
        req = urllib.request.Request(url, data=body, headers={'User-Agent': 'chemical-identifiers-script'})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            if exc.code in (429, 500, 502, 503, 504):
                delay = min(120, 5 * 2 ** attempt)
                print(f'  PubChem busy ({exc.code}), waiting {delay}s', flush=True)
                time.sleep(delay)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as exc:
            delay = min(120, 5 * 2 ** attempt)
            print(f'  network error ({exc}), waiting {delay}s', flush=True)
            time.sleep(delay)
    raise RuntimeError(f'PubChem kept failing for {url}')


def cas_ok(cas):
    digits = cas.replace('-', '')
    total = sum((i + 1) * int(d) for i, d in enumerate(reversed(digits[:-1])))
    return total % 10 == int(digits[-1])


def main(in_path, out_path):
    keys = []
    with open(in_path, encoding='utf-8') as f:
        for line in f:
            key = line.split('\t')[0].strip().upper()
            if key and key not in keys:
                keys.append(key)
    partial = out_path + '.partial.jsonl'
    cids = {}
    if os.path.exists(partial):
        with open(partial, encoding='utf-8') as f:
            for line in f:
                row = json.loads(line)
                cids[row['key']] = row['cid']
    print(f'{len(keys)} InChIKeys, {len(cids)} already looked up', flush=True)

    # 1. InChIKey -> CID, one request each.
    with open(partial, 'a', encoding='utf-8') as out:
        for i, key in enumerate(keys, 1):
            if key in cids:
                continue
            data = _request(f'{BASE}/compound/inchikey/{key}/cids/JSON')
            found = (data or {}).get('IdentifierList', {}).get('CID') or []
            cid = found[0] if found and found[0] else None
            cids[key] = cid
            out.write(json.dumps({'key': key, 'cid': cid}) + '\n')
            out.flush()
            if i % 200 == 0:
                print(f'  {i}/{len(keys)} keys', flush=True)

    # 2. Properties and synonyms, 100 CIDs per request.
    unique = sorted({c for c in cids.values() if c})
    props, syns = {}, {}
    for start in range(0, len(unique), BATCH):
        chunk = ','.join(str(c) for c in unique[start:start + BATCH])
        data = _request(f'{BASE}/compound/cid/property/{PROPERTIES}/JSON', {'cid': chunk}) or {}
        for rec in data.get('PropertyTable', {}).get('Properties', []):
            props[rec['CID']] = rec
        data = _request(f'{BASE}/compound/cid/synonyms/JSON', {'cid': chunk}) or {}
        for rec in data.get('InformationList', {}).get('Information', []):
            syns[rec['CID']] = rec.get('Synonym', [])
        print(f'  details {min(start + BATCH, len(unique))}/{len(unique)} CIDs', flush=True)

    chemicals = {}
    for key in keys:
        cid = cids.get(key)
        if not cid:
            chemicals[key] = {}
            continue
        rec = props.get(cid, {})
        synonyms = syns.get(cid, [])
        cas = next((s for s in synonyms if CAS_RE.match(s) and cas_ok(s)), None)
        dtxsid = next((s for s in synonyms if DTXSID_RE.match(s)), None)
        weight = rec.get('MolecularWeight')
        entry = {
            'cid': cid,
            'title': rec.get('Title'),
            'formula': rec.get('MolecularFormula'),
            'molecular_weight': round(float(weight), 2) if weight not in (None, '') else None,
            'iupac_name': rec.get('IUPACName'),
            'smiles': rec.get('SMILES'),
            'cas': cas,
            'dtxsid': dtxsid,
        }
        chemicals[key] = {k: v for k, v in entry.items() if v not in (None, '')}

    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump({
            'source': 'PubChem PUG REST (https://pubchem.ncbi.nlm.nih.gov), looked up by InChIKey',
            'fetched': time.strftime('%Y-%m-%d'),
            'chemicals': chemicals,
        }, f, indent=0, sort_keys=True, ensure_ascii=False)
    found = sum(1 for v in chemicals.values() if v)
    print(f'Done: {found}/{len(keys)} found in PubChem, written to {out_path}', flush=True)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
