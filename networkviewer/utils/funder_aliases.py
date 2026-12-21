"""Roll up funder sub-units into their parent funder.

Crossref's funder registry lists many National Science Foundation divisions,
directorates and offices as separate funders ("division of chemistry",
"directorate for engineering", ...). Shown separately, they split NSF into
dozens of small nodes and bars, so they are merged into "national science
foundation" when the data is loaded.
"""
import re

from .funding_stats import FUNDING_PLACEHOLDERS

NSF = 'national science foundation'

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


def canonical_funder(name):
    """Return the parent funder's name for a sub-unit, else the name unchanged."""
    key = str(name or '').strip().lower()
    if key in NSF_SUBUNITS or _NSF_PROGRAM.match(key):
        return NSF
    return str(name or '').strip()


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
            refreshed.append(f"{name} [{category}]")
        else:
            refreshed.append(item)
    return refreshed
