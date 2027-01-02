"""Facts panels and written summaries for chemicals, without Wikipedia.

Two files feed a chemical page:

* ``data/chemical_identifiers.json`` holds machine-collected identifiers keyed
  by InChIKey: PubChem CID, CAS number, EPA CompTox DTXSID, molecular formula,
  molecular weight, IUPAC name and SMILES. It is built by
  ``scripts/fetch_chemical_identifiers.py`` from PubChem and never edited by
  hand. Keys missing from it are looked up in PubChem at request time and kept
  in ``data/cache/pubchem/identifiers.json``.
* ``data/chemical_summaries.json`` holds summaries written for this site, each
  citing authoritative sources (PubChem, EPA CompTox, ECHA, US EPA, ATSDR...).
  A summary can also mark the entry as a mixture, a polymer or a mineral, for
  which a single drawn molecule would mislead.

The site draws structures itself from the SMILES, so no image is fetched.
"""

import json
import logging
import os
import re
import threading

from django.conf import settings

logger = logging.getLogger(__name__)

IDENTIFIERS_FILE = os.path.join(settings.BASE_DIR, 'data', 'chemical_identifiers.json')
SUMMARIES_FILE = os.path.join(settings.BASE_DIR, 'data', 'chemical_summaries.json')
RUNTIME_CACHE_FILE = os.path.join(settings.BASE_DIR, 'data', 'cache', 'pubchem', 'identifiers.json')

# What the structure box shows.
MOLECULE = 'molecule'   # draw the SMILES
FORMULA = 'formula'     # show the formula only (elements, ions, salts, metal oxides)
MIXTURE = 'mixture'     # a mixture or a class of related compounds
POLYMER = 'polymer'     # long chains of a repeating unit
MINERAL = 'mineral'     # a crystalline solid, no discrete molecule
GROUP = 'group'         # a word for a family of compounds ("aldehydes", "estrogens")

STRUCTURE_NOTES = {
    MIXTURE: 'A mixture of related compounds, so no single structure is shown.',
    POLYMER: 'A polymer made of long chains of a repeating unit, so no single structure is shown.',
    MINERAL: 'A crystalline mineral, so it has no single molecule to draw.',
    GROUP: 'A name for a group of related compounds, so no single structure is shown.',
}

# Names that are mixtures, polymers or minerals whatever single record PubChem
# links them to (PubChem gives "naphthenic acids" one arbitrary acid).
_MIXTURE_RE = re.compile(
    r'\b(?:naphthenic acids?|humic(?: acids?| substances?)?|fulvic(?: acids?)?|'
    r'crude oil|petroleum|diesel(?: fuel)?|gasoline|kerosene|jet fuel|bitumen|asphalt|'
    r'creosote|coal tar|tar|soot|black carbon|biochar|activated carbon|char|coke|'
    r'natural organic matter|dissolved organic (?:matter|carbon)|organic matter|'
    r'lignin|tannins?|surfactants?|essential oils?|mineral oil|paraffin wax|'
    r'oil sands? process(?:-affected)? water|bio-?oil|biodiesel|syngas)\b'
)
_POLYMER_RE = re.compile(
    r'^(?:poly(?:ethylene|propylene|styrene|vinyl chloride|ethylene terephthalate|amide|'
    r'urethane|carbonate|lactic acid|methyl methacrylate|acrylamide|tetrafluoroethylene|'
    r'dimethylsiloxane|ethylene glycol|vinyl alcohol|vinylpyrrolidone)s?|'
    r'pe|pp|ps|pvc|pet|pmma|ptfe|pdms|peg|pla|nylon(?:[- ]?\d+(?:,\d+)?)?|cellulose|chitosan|'
    r'chitin|starch|microplastics?|nanoplastics?|plastics?|g-c3n4|graphitic carbon nitride|carbon nitride)$'
)
_MINERAL_NAMES = frozenset((
    'quartz', 'goethite', 'hematite', 'haematite', 'magnetite', 'maghemite', 'calcite',
    'aragonite', 'dolomite', 'gypsum', 'ferrihydrite', 'lepidocrocite', 'akaganeite',
    'schwertmannite', 'jarosite', 'birnessite', 'pyrolusite', 'todorokite', 'kaolinite',
    'montmorillonite', 'illite', 'smectite', 'vermiculite', 'chlorite', 'muscovite',
    'biotite', 'feldspar', 'albite', 'gibbsite', 'boehmite', 'corundum', 'anatase', 'rutile',
    'brookite', 'pyrite', 'mackinawite', 'greigite', 'siderite', 'vivianite', 'apatite',
    'hydroxyapatite', 'fluorapatite', 'struvite', 'barite', 'cerussite', 'galena',
    'sphalerite', 'cinnabar', 'zeolite', 'zeolites', 'bentonite', 'clay', 'clays',
    'green rust', 'magadiite', 'hectorite', 'nontronite', 'olivine', 'serpentine',
    'chrysotile', 'asbestos', 'mica', 'talc', 'ettringite', 'portlandite', 'brucite',
    'periclase', 'wustite', 'cuprite', 'tenorite', 'zincite', 'cassiterite', 'scorodite',
))

# Words for a family of compounds that the data links to one arbitrary member.
_GROUP_RE = re.compile(
    r'^(?:estrogens?|oestrogens?|androgens?|steroids?|hormones?|aldehydes|ketones|alcohols|'
    r'thiols?|amines?|phenols|quinones|oxides?|methyl|ethyl|hydrocarbons|alkanes|alkenes|'
    r'aromatics|sugars|amino acids|fatty acids|organic acids|carboxylic acids|metals|'
    r'heavy metals|trace metals|nutrients|halides|radicals|antibiotics|pesticides|herbicides|'
    r'insecticides|fungicides|pharmaceuticals|flame retardants|plasticizers|plasticisers|'
    r'sugars?|esters?|ethers?|disulfides?|sulfonamides?|sulfones?|sterols?|epoxides?|'
    r'phenylpropanoids?|flavonols?|flavonoids|bile acids?|schiff bases?|saponins?|'
    r'sesquiterpenes?|triterpenes?|triterpenoids?|isoflavones?|imines?|carbamates|porphyrins?|'
    r'imidazolium|glucosides?|glucuronides?|diols?|dicarboxylic acids?|cannabinoids?|'
    r'hydrides?|β-lactams?|beta-lactams?|tocopherols|procyanidins|proanthocyanidins|'
    r'ginsenosides|pyrazines|triazoles|triazines|azo dyes|alkaloids|polyphenols|terpenes|'
    r'anthocyanins|catechins|carotenoids|peptides|proteins|lipids|polysaccharides)$'
)

_CAS_RE = re.compile(r'^\d{2,7}-\d{2}-\d$')
_DTXSID_RE = re.compile(r'^DTXSID\d+$')
_FORMULA_ELEMENT_RE = re.compile(r'([A-Z][a-z]?)(\d*)')
_NONMETALS = frozenset('H B C N O F Si P S Cl As Se Br Te I He Ne Ar Kr Xe'.split())

_lock = threading.Lock()
_identifiers = None
_summaries = None
_runtime_cache = None


def _load_json(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError) as exc:
        if os.path.exists(path):
            logger.warning("Could not read %s: %s", path, exc)
        return default


def _fold(name):
    return ' '.join(str(name or '').split()).casefold()


def load_identifiers(path=IDENTIFIERS_FILE):
    data = _load_json(path, {})
    return data.get('chemicals', data) if isinstance(data, dict) else {}


def load_summaries(path=SUMMARIES_FILE):
    """Return ({inchikey: summary}, {folded name: summary})."""
    data = _load_json(path, {})
    by_key, by_name = {}, {}
    for entry in data.get('summaries', []) if isinstance(data, dict) else []:
        public = {k: v for k, v in entry.items() if k not in {'aliases'}}
        for key in entry.get('inchikeys', []) or []:
            by_key[key.strip().upper()] = public
        for name in [entry.get('name')] + list(entry.get('aliases', []) or []):
            if name:
                by_name[_fold(name)] = public
    return by_key, by_name


def _ensure_loaded():
    global _identifiers, _summaries, _runtime_cache
    if _identifiers is None:
        _identifiers = load_identifiers()
    if _summaries is None:
        _summaries = load_summaries()
    if _runtime_cache is None:
        _runtime_cache = _load_json(RUNTIME_CACHE_FILE, {})


def reset_cache():
    global _identifiers, _summaries, _runtime_cache
    _identifiers = _summaries = _runtime_cache = None


# ---------------------------------------------------------------- identifiers

def pick_cas(synonyms):
    """First CAS-shaped synonym whose check digit is right, or None."""
    for name in synonyms or []:
        name = str(name).strip()
        if _CAS_RE.match(name) and cas_check_digit_ok(name):
            return name
    return None


def cas_check_digit_ok(cas):
    digits = cas.replace('-', '')
    body, check = digits[:-1], int(digits[-1])
    total = sum((i + 1) * int(d) for i, d in enumerate(reversed(body)))
    return total % 10 == check


def pick_dtxsid(synonyms):
    for name in synonyms or []:
        name = str(name).strip()
        if _DTXSID_RE.match(name):
            return name
    return None


def identifiers_from_pubchem(record, synonyms=()):
    """The identifier entry stored for one PubChem property record."""
    entry = {
        'cid': record.get('CID'),
        'title': record.get('Title'),
        'formula': record.get('MolecularFormula'),
        'molecular_weight': record.get('MolecularWeight'),
        'iupac_name': record.get('IUPACName'),
        'smiles': record.get('SMILES') or record.get('IsomericSMILES') or record.get('CanonicalSMILES'),
        'cas': pick_cas(synonyms),
        'dtxsid': pick_dtxsid(synonyms),
    }
    if entry['molecular_weight'] is not None:
        try:
            entry['molecular_weight'] = round(float(entry['molecular_weight']), 2)
        except (TypeError, ValueError):
            entry['molecular_weight'] = None
    return {k: v for k, v in entry.items() if v not in (None, '')}


def _fetch_from_pubchem(inchikey):
    """Look one InChIKey up in PubChem; None when PubChem has no record or fails."""
    try:
        import pubchempy as pcp
        compounds = pcp.get_compounds(inchikey, 'inchikey')
        if not compounds:
            return {}
        c = compounds[0]
        synonyms = []
        try:
            synonyms = c.synonyms or []
        except Exception:
            synonyms = []
        record = {
            'CID': c.cid,
            'MolecularFormula': c.molecular_formula,
            'MolecularWeight': c.molecular_weight,
            'IUPACName': c.iupac_name,
            'SMILES': getattr(c, 'isomeric_smiles', None) or getattr(c, 'canonical_smiles', None),
            'Title': synonyms[0] if synonyms else None,
        }
        return identifiers_from_pubchem(record, synonyms)
    except Exception as exc:
        logger.info("PubChem identifier lookup failed for %s: %s", inchikey, exc)
        return None


def get_identifiers(inchikey, allow_network=True):
    """Stored identifiers for an InChIKey, fetching and caching unseen keys."""
    if not inchikey or inchikey == 'Error':
        return {}
    key = inchikey.strip().upper()
    _ensure_loaded()
    if key in _identifiers:
        return _identifiers[key] or {}
    if key in _runtime_cache:
        return _runtime_cache[key] or {}
    if not allow_network:
        return {}
    found = _fetch_from_pubchem(key)
    if found is None:
        return {}
    with _lock:
        _runtime_cache[key] = found
        try:
            os.makedirs(os.path.dirname(RUNTIME_CACHE_FILE), exist_ok=True)
            tmp = RUNTIME_CACHE_FILE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(_runtime_cache, f)
            os.replace(tmp, RUNTIME_CACHE_FILE)
        except OSError as exc:
            logger.warning("Could not write %s: %s", RUNTIME_CACHE_FILE, exc)
    return found


# ---------------------------------------------------------------- structure

def formula_elements(formula):
    return [el for el, _ in _FORMULA_ELEMENT_RE.findall(str(formula or ''))]


def name_structure_kind(name):
    """MIXTURE, POLYMER, MINERAL or GROUP when the name alone says so, else None."""
    folded = _fold(name)
    if not folded:
        return None
    if folded in _MINERAL_NAMES:
        return MINERAL
    if _GROUP_RE.match(folded):
        return GROUP
    if _POLYMER_RE.match(folded):
        return POLYMER
    if _MIXTURE_RE.search(folded):
        return MIXTURE
    return None


def structure_kind(name, identifiers, summary=None):
    """How the structure box should show this chemical."""
    if summary and summary.get('structure') in STRUCTURE_NOTES:
        return summary['structure']
    by_name = name_structure_kind(name)
    if by_name:
        return by_name
    smiles = identifiers.get('smiles')
    elements = formula_elements(identifiers.get('formula'))
    if not smiles or not elements:
        return FORMULA if elements else None
    # Organic compounds (carbon present) and small molecules made only of
    # non-metals (ozone, ammonia, SO2) are drawn; single atoms, ions of one
    # element and metal salts or oxides are shown as a formula.
    distinct = set(elements)
    if 'C' in distinct:
        return MOLECULE
    if distinct <= _NONMETALS and len(re.sub(r'[^A-Za-z]', '', smiles)) > 2 and '.' not in smiles:
        return MOLECULE
    return FORMULA


# ---------------------------------------------------------------- links

def source_links(inchikey, identifiers):
    links = []
    cid = identifiers.get('cid')
    if cid:
        links.append({'label': 'PubChem', 'url': f'https://pubchem.ncbi.nlm.nih.gov/compound/{cid}'})
    elif inchikey:
        links.append({'label': 'PubChem', 'url': f'https://pubchem.ncbi.nlm.nih.gov/#query={inchikey}'})
    dtxsid = identifiers.get('dtxsid')
    if dtxsid:
        links.append({'label': 'EPA CompTox', 'url': f'https://comptox.epa.gov/dashboard/chemical/details/{dtxsid}'})
    elif inchikey:
        links.append({'label': 'EPA CompTox', 'url': f'https://comptox.epa.gov/dashboard/search-results?input_type=synonym&inputs={inchikey}'})
    cas = identifiers.get('cas')
    if cas:
        links.append({'label': 'ECHA', 'url': f'https://chem.echa.europa.eu/substance-search?searchText={cas}'})
    return links


def resolve_sources(sources, inchikey, identifiers):
    """Summary sources with 'auto' entries turned into this chemical's record links."""
    auto = {link['label']: link for link in source_links(inchikey, identifiers)}
    exact = {'pubchem': bool(identifiers.get('cid')), 'comptox': bool(identifiers.get('dtxsid'))}
    labels = {'pubchem': 'PubChem', 'comptox': 'EPA CompTox'}
    resolved = []
    for source in sources or []:
        kind = source.get('auto')
        if kind:
            # Only cite a record we actually found, not a search page.
            if exact.get(kind) and labels.get(kind) in auto:
                resolved.append({'label': source.get('label') or labels[kind], 'url': auto[labels[kind]]['url']})
        elif source.get('url'):
            resolved.append({'label': source.get('label') or source['url'], 'url': source['url']})
    return resolved


# ---------------------------------------------------------------- profile

def get_summary(name=None, inchikey=None):
    _ensure_loaded()
    by_key, by_name = _summaries
    if inchikey and inchikey.strip().upper() in by_key:
        return by_key[inchikey.strip().upper()]
    return by_name.get(_fold(name)) if name else None


def chemical_profile(name, inchikey=None, allow_network=True):
    """Everything the chemical page shows about one chemical.

    Returns {name, inchikey, cid, cas, dtxsid, formula, molecular_weight,
    iupac_name, smiles, structure, structure_note, summary, summary_sources,
    summary_reviewed, links}. ``smiles`` is only set when ``structure`` is
    "molecule", so the page never draws one arbitrary member of a mixture.
    """
    key = inchikey.strip().upper() if inchikey and inchikey != 'Error' else None
    summary = get_summary(name, key)
    early_kind = (summary or {}).get('structure') or name_structure_kind(name)
    skip_lookup = early_kind in {MIXTURE, POLYMER, GROUP}
    ids = dict(get_identifiers(key, allow_network=allow_network)) if key and not skip_lookup else {}
    kind = structure_kind(name, ids, summary)
    # A mixture, polymer or group name is linked to one arbitrary member, so
    # its identifiers would describe the wrong thing. A mineral keeps them.
    mixture_like = kind in {MIXTURE, POLYMER, GROUP}
    profile = {
        'name': name,
        'inchikey': None if mixture_like else key,
        'cid': None if mixture_like else ids.get('cid'),
        'cas': (summary or {}).get('cas') or (None if mixture_like else ids.get('cas')),
        'dtxsid': None if mixture_like else ids.get('dtxsid'),
        'formula': None if mixture_like else ids.get('formula'),
        'molecular_weight': None if mixture_like else ids.get('molecular_weight'),
        'iupac_name': None if mixture_like else ids.get('iupac_name'),
        'smiles': ids.get('smiles') if kind == MOLECULE else None,
        'structure': kind,
        'structure_note': STRUCTURE_NOTES.get(kind),
        'summary': (summary or {}).get('summary'),
        'summary_sources': resolve_sources((summary or {}).get('sources'), key, ids),
        'summary_reviewed': (summary or {}).get('last_reviewed'),
        'links': [] if mixture_like else source_links(key, ids),
    }
    if mixture_like and summary:
        profile['links'] = list(summary.get('links', []))
    return profile
