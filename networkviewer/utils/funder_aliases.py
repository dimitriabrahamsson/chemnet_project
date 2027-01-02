"""Roll up funder sub-units into their parent funder.

Crossref's funder registry lists many National Science Foundation divisions,
directorates and offices as separate funders ("division of chemistry",
"directorate for engineering", ...). Shown separately, they split NSF into
dozens of small nodes and bars, so they are merged into "national science
foundation" when the data is loaded.
"""
import sys
import re
import unicodedata
from collections import Counter
from functools import lru_cache

from .funder_merges import FUNDER_MERGES
from .funding_stats import FUNDING_PLACEHOLDERS

NSF = 'National Science Foundation'

# Sub-units seen in the data. Listed explicitly because "division of ..."
# alone is not specific to NSF (e.g. "division of cancer prevention, national
# cancer institute").
NSF_SUBUNITS = frozenset({
    'division of chemical, bioengineering, environmental, and transport systems',
    'division of chemistry',
    'division of atmospheric and geospace sciences',
    'division of graduate education',
    'division of engineering education and centers',
    'division of earth sciences',
    'division of ocean sciences',
    'division of biological infrastructure',
    'division of environmental biology',
    'office of international science and engineering',
    'division of electrical, communications and cyber systems',
    'division of materials research',
    'division of civil, mechanical and manufacturing innovation',
    'office of polar programs',
    'division of information and intelligent systems',
    'directorate for geosciences',
    'division of emerging frontiers',
    'division of human resource development',
    'division of social and economic sciences',
    'office of integrative activities',
    'directorate for engineering',
    'division of polar programs',
    'division of industrial innovation and partnerships',
    'division of molecular and cellular biosciences',
    'division of undergraduate education',
    'division of computer and network systems',
    'division of integrative organismal systems',
    'directorate for biological sciences',
    'division of emerging frontiers in research and innovation',
    'division of behavioral and cognitive sciences',
    'division of advanced cyberinfrastructure',
    'division of emerging frontiers and multidisciplinary activities',
    'division of antarctic sciences',
    'division of arctic sciences',
    'division of computing and communication foundations',
    'division of research on learning in formal and informal settings',
    'directorate for social, behavioral and economic sciences',
    'directorate for education and human resources',
    'division of equity for excellence in stem',
    'division of mathematical sciences',
    'division of research, innovation, synergies, and education',
    'directorate for mathematical and physical sciences',
    'directorate for computer and information science and engineering',
    'directorate for technology, innovation and partnerships',
    'division of physics',
    'division of astronomical sciences',
})

# "nsf career", "nsf graduate research fellowship program", ...
_NSF_PROGRAM = re.compile(r'^nsf\b')

PARENT_CATEGORY = {NSF: 'Government'}


_STOPWORDS = frozenset({'of', 'for', 'and', 'the', 'in', 'on', 'at', 'to'})
_LEGAL_SUFFIX = re.compile(
    r'(?:,?\s+(?:inc|incorporated|corporation|corp|company|co|ltd|limited|llc|plc|ag|gmbh'
    r'|s\.?a|b\.?v|n\.?v|s\.?p\.?a|co\.,? ltd)\.?)+$',
    re.IGNORECASE,
)
_TRAILING_PARENS = re.compile(r'\s*\(([^()]*)\)\s*$')


def _is_abbreviation(inner, base):
    """True if "(inner)" after ``base`` only repeats an acronym of it, like
    "Department for Environment, Food and Rural Affairs (Defra)" or "(NSF)"."""
    inner = inner.strip()
    if inner.isupper() and len(inner) <= 8 and ' ' not in inner:
        return True
    words = re.findall(r'[A-Za-z0-9]+', base.replace('&', ' and '))
    initials = ''.join(w[0] for w in words).casefold()
    content = ''.join(w[0] for w in words if w.casefold() not in _STOPWORDS).casefold()
    return inner.casefold() in (initials, content)


@lru_cache(maxsize=None)
def name_key(name):
    """A spelling-insensitive key for a funder name.

    Two names with the same key are the same funder written differently:
    case, accents, punctuation, "&" vs "and", a leading "The", quotes, a
    trailing acronym in brackets or a legal suffix such as "Inc." or "Ltd".
    Words are never dropped from the middle, so "Ministry of Environment" and
    "Ministry of the Environment" (different countries) stay apart.
    """
    text = unicodedata.normalize('NFKD', str(name or '')).encode('ascii', 'ignore').decode()
    text = text.replace('\\', '').strip(' "\'')
    match = _TRAILING_PARENS.search(text)
    if match and _is_abbreviation(match.group(1), text[:match.start()]):
        text = text[:match.start()]
    text = re.sub(r'^the\s+', '', text.strip(), flags=re.IGNORECASE)
    text = _LEGAL_SUFFIX.sub('', text)
    text = text.replace('&', ' and ').casefold()
    text = re.sub(r'[^a-z0-9]+', ' ', text)
    text = re.sub(r'\bu s\b', 'us', text)
    return ' '.join(text.split())


# Hand-checked merges (utils/funder_merges.py), by key.
_MERGE_TARGETS = {}
for _canonical, _variants in FUNDER_MERGES.items():
    for _variant in (_canonical,) + tuple(_variants):
        _MERGE_TARGETS[name_key(_variant)] = _canonical

# Spelling variants seen in the loaded data, by key (see merge_funder_variants).
_PREFERRED = {}
# Shown name -> every name in the data that is shown under it.
_MEMBERS = {}


def canonical_funder(name):
    """Return the name a funder is shown under: its parent for a sub-unit, the
    hand-checked name for a known duplicate, else its most used spelling."""
    text = str(name or '').strip()
    lowered = text.lower()
    if lowered in NSF_SUBUNITS or _NSF_PROGRAM.match(lowered):
        return NSF
    key = name_key(text)
    return _MERGE_TARGETS.get(key) or _PREFERRED.get(key) or text


US_EPA = 'U.S. Environmental Protection Agency'
_BARE_EPA = frozenset({name_key('Environmental Protection Agency'), name_key('EPA')})
_US_STATES = (
    'Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|'
    'Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|'
    'Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|'
    'North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|'
    'South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|'
    'District of Columbia'
)
_US_AFFILIATION = re.compile(r'\b(?:USA|U\.S\.A?\.?|United States|' + _US_STATES + r')\b')
_KNOWN_AFFILIATION = re.compile(r'[A-Za-z]{3,}')


def resolve_us_epa(funding_text, affiliations):
    """Show a bare "Environmental Protection Agency" or "EPA" as the U.S. EPA,
    unless the study lists author affiliations and none of them is in the US
    (then it is likely another country's agency and stays as written).
    State agencies such as "California Environmental Protection Agency" have
    their own names and are not touched."""
    if not isinstance(funding_text, str) or not funding_text.strip():
        return funding_text
    parts = [part.strip() for part in funding_text.split(';')]
    if not any(name_key(part) in _BARE_EPA for part in parts):
        return funding_text
    affiliations = affiliations if isinstance(affiliations, str) else ''
    known = _KNOWN_AFFILIATION.search(re.sub(r'(?i)not found', '', affiliations))
    if known and not _US_AFFILIATION.search(affiliations):
        return funding_text
    seen, merged = set(), []
    for part in parts:
        name = US_EPA if name_key(part) in _BARE_EPA else part
        if name and name.lower() not in seen:
            seen.add(name.lower())
            merged.append(name)
    return '; '.join(merged)


def merge_funder_variants(funding_texts):
    """Learn each funder's most used spelling from the studies' "a; b; c"
    funding strings, so that every spelling of a name is shown as one funder.

    Call once on the loaded data, before canonicalize_funding_text.
    """
    counts = Counter()
    for text in funding_texts:
        if isinstance(text, str):
            counts.update({part.strip() for part in text.split(';') if part.strip()})
    best = {}
    for name, count in counts.items():
        key = name_key(name)
        if not key:
            continue
        # Most studies wins; on a tie prefer no leading "the"/quote, then accents kept.
        rank = (count, not re.match(r'^(the\s|["\'“‘])', name, re.IGNORECASE), not name.isascii(), name)
        if key not in best or rank > best[key][0]:
            best[key] = (rank, name)
    _PREFERRED.clear()
    _PREFERRED.update({key: name for key, (_, name) in best.items()})
    _MEMBERS.clear()
    for name, count in counts.items():
        _MEMBERS.setdefault(canonical_funder(name), Counter())[name] += count


def inherit_merged_categories(categories, records, classify=None):
    """Give a merged funder with no category the category of the names it
    absorbed (e.g. "Grantová Agentura České Republiky" is classified, the
    shown spelling is not). The most used variant's category wins.

    ``categories`` and ``records`` are updated in place as in
    funder_rules.fill_unknown_categories; ``classify`` is an optional
    name -> category fallback for variants the file does not list.
    Returns how many names got a category.
    """
    unknown = ('', None, 'Unknown')
    filled = 0
    for shown, members in _MEMBERS.items():
        if categories.get(shown, 'Unknown') not in unknown:
            continue
        for name, _ in members.most_common():
            category = categories.get(name, 'Unknown')
            if category in unknown and classify is not None:
                category = classify(name)
            if category not in unknown:
                categories[shown] = category
                record = records.get(shown)
                records[shown] = {**record, 'category': category} if isinstance(record, dict) else category
                filled += 1
                break
    return filled


def canonicalize_funding_text(text):
    """Merge sub-units in a study's "a; b; c" funding string, keeping order and
    listing each funder once."""
    if not isinstance(text, str) or not text.strip():
        return text
    seen, merged = set(), []
    for part in text.split(';'):
        name = canonical_funder(part)
        if name and name.lower() not in seen:
            seen.add(name.lower())
            merged.append(name)
    return '; '.join(merged)


def canonicalize_classified_funders(items):
    """Clean a list of "name [Category]" entries: merge sub-units, drop the
    "not found" placeholder and list each funder once."""
    if not isinstance(items, list):
        return items
    seen, cleaned = set(), []
    for item in items:
        text = str(item or '').strip()
        if not text:
            continue
        name, category = text, None
        if text.endswith(']') and ' [' in text:
            name, category = text[:-1].rsplit(' [', 1)
        if name.strip().lower() in FUNDING_PLACEHOLDERS:
            continue
        parent = canonical_funder(name)
        if parent != name.strip():
            name, category = parent, PARENT_CATEGORY.get(parent, category)
        key = name.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(f"{name} [{category}]" if category else name)
    return cleaned


def refresh_funder_categories(items, classifications):
    """Re-label "name [Category]" entries with the current classifications.

    The per-chemical, per-university and per-researcher lists come from CSVs
    built by the pipeline, so their categories can be older than
    data/company_classifications.json (e.g. funders later classified as
    industry-funded nonprofits).
    """
    if not isinstance(items, list) or not classifications:
        return items
    refreshed = []
    for item in items:
        text = str(item or '').strip()
        if text.endswith(']') and ' [' in text:
            name, category = text[:-1].rsplit(' [', 1)
            current = classifications.get(name) or classifications.get(name.strip().lower())
            if isinstance(current, str) and current:
                category = current
            # Interned: the same few thousand labels repeat across millions of list entries.
            refreshed.append(sys.intern(f"{name} [{category}]"))
        else:
            refreshed.append(item)
    return refreshed
