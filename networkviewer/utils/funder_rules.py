"""Name-based rules that categorize funders the classifications file misses.

``data/company_classifications.json`` is a hand-built lookup, so a funder name
that is not in it (or is in it as ``Unknown``) shows as "Not Recognized" even
when the name says what it is: "Ministerio de Ciencia", "State Key Laboratory
of ...", "Stiftelsen för ...", "Total S.A.". These rules read those signals,
in several languages. They only fill gaps: a category set in the
classifications file always wins.

Rules are checked in order and the first match decides. Specific programmes
come first (Sea Grant is NOAA even when a university runs it), then
corporate foundations, companies, foundations, universities and government.
"""
import re
import unicodedata

UNKNOWN = 'Unknown'


def _fold(name):
    """Lower case without accents, so "Ministère" and "ministere" match."""
    text = unicodedata.normalize('NFKD', str(name or ''))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', text.casefold()).strip()


def _any(*patterns):
    return re.compile('|'.join(f'(?:{p})' for p in patterns))


# Programmes and institutes whose names could fit several rules below.
_GOVERNMENT_FIRST = _any(
    r'\bsea grant\b',
    r'\bcsir\b',
    r'\bstate key (joint )?lab',
    r'\b(national|state|provincial|municipal|ministry|state environmental protection)\b.*\bkey lab',
    r'\bkey laborator(y|ies) of\b',
    r'\bnational (engineering )?(research )?(laborator(y|ies)|labs?)\b',
    r'\bnational (engineering|technology) research center\b',
    r'\b(chinese|russian|polish|czech|slovak|hungarian|bulgarian|national|polish|austrian|romanian|serbian|'
    r'pakistan|korea[n]?|taiwan|israel|indian|american) academy of (agricultural )?sciences?\b',
    r'\bacademia sinica\b',
    r'\bchinese academy of (engineering|forestry|fishery|meteorological|environmental|agricultural|tropical|geological)',
    r'\bhelmholtz\b', r'\bmax[- ]planck\b', r'\bleibniz\b', r'\bfraunhofer\b',
    r'\bcentre national de la recherche\b', r'\bcnrs\b', r'\binserm\b', r'\binrae?\b', r'\bifremer\b',
    r'\bconsiglio nazionale delle ricerche\b', r'\bconsejo superior de investigaciones\b', r'\bcsic\b',
    r'\beidgenossische\b', r'\beawag\b', r'\bempa\b', r'\bpaul scherrer\b',
    r'\bnasa\b', r'\bnoaa\b', r'\bnih\b', r'\busda\b', r'\bu\.?s\.? (army|navy|air force|geological|fish|forest)',
    r'\b(horizon 2020|h2020|horizon europe|seventh framework|framework programme|fp7)\b',
    r'\bmarie (sklodowska|curie)\b', r'\beuropean (union|commission|research council|regional development)\b',
    r'\b(erc|eu)\b',
    r'\bminist', r'\bagencia estatal\b', r'\bagencia de gestio\b',
    r'\bfundacao\b.*\bde amparo\b', r'\bfundacion para la ciencia\b',
    r'\b(talents?|thousand|hundred) (talents?|plan|program|programme|project|scholars?)\b',
    r'\bchangjiang scholars?\b', r'\b(973|863|111) (program|project)\b',
    r'\bnatural science foundation\b', r'\bscience foundation of china\b',
    r'\bnational (science|research) foundation\b',
    r'\bpostdoctoral science foundation\b',
    r'\bresearch council\b', r'\bforskningsrad', r'\bforskningsradet\b', r'\btutkimusneuvosto\b',
    r'\bvetenskapsradet\b', r'\bformas\b', r'\bvinnova\b', r'\btekes\b', r'\bnordforsk\b',
    r'\bnaturvardsverket\b', r'\bmiljostyrelsen\b',
)

# Well-known companies whose names carry no legal suffix.
_KNOWN_COMPANY = (
    r'\b(exxon ?mobil|exxon|chevron|conocophillips|statoil|equinor|petrobras|saudi aramco|aramco|sinopec|'
    r'petrochina|cnooc|cnpc|repsol|totalenergies|suncor|syncrude|imperial oil|dow chemical|dow corning|dupont|'
    r'chemours|basf|bayer|monsanto|syngenta|corteva|3m|procter (and|&) gamble|unilever|nestle|'
    r'johnson (and|&) johnson|pfizer|novartis|hoffmann-la roche|glaxosmithkline|astrazeneca|sanofi|eli lilly|'
    r'abbvie|general electric|general motors|ford motor|toyota motor|volkswagen|daimler|robert bosch|siemens|'
    r'ibm|samsung|hitachi|mitsubishi|panasonic|huawei|veolia|xylem|trojan technologies|arcadis|ch2m|aecom|'
    r'tetra tech|akzo ?nobel|solvay|arkema|evonik|lanxess|clariant|henkel|kimberly-clark|cargill|'
    r'archer daniels midland|coca-cola|pepsico|rio tinto|bhp|glencore|anglo american|alcoa|nalco|ecolab|'
    r'halliburton|schlumberger|baker hughes|duke energy|exelon|pacific gas and electric|electricite de france|'
    r'engie|vattenfall|iberdrola|state grid corporation)\b'
)
# Short company names that are also ordinary words: only the bare name counts.
_KNOWN_COMPANY_BARE = (
    r'^(shell|bp|eni|total|dow|mobil|merck|roche|gsk|google|apple|amazon|intel|microsoft|vale|suez|edf|teck|'
    r'williams|petrobras|statoil)'
    r'( (s\.?a|sa|se|plc|inc|ag|co|corp|corporation|company|group|oil|chemical|global|canada|usa|limited|ltd)\.?)*$'
)

# A foundation named after a company: Dimitri counts these as industry-funded
# nonprofits.
_COMPANY_WORD = (
    r'\b(inc|incorporated|corp|corporation|company|co|ltd|limited|llc|gmbh|ag|s\.?a|s\.?p\.?a|plc|b\.?v|'
    r'n\.?v|a/s|asa|oyj?|kk|k\.k|pty|s\.?r\.?l|sas|se)\b\.?'
)
_CORPORATE_FOUNDATION = re.compile(
    r'(' + _KNOWN_COMPANY + r'.*\b(foundation|fund|stiftung|fondation|fundacion|fundacao)\b)|'
    r'(' + _COMPANY_WORD + r'.*\b(foundation|fund|stiftung|fondation|fundacion|fundacao|charitable trust)\b)'
    r'|(\b(foundation|stiftung|fondation|fundacion|fundacao)\b.*' + _COMPANY_WORD + r')'
)

_FOUNDATION_FIRST = _any(
    r'\bnational geographic\b', r'\bchina medical board\b', r'\bthrasher research fund\b',
    r'\bborch-hoppess\b', r'\benvironment and health fund\b', r'\bgreat lakes protection fund\b',
)

_INDUSTRY_NONPROFIT = _any(
    r'\btrade association\b', r'\bindustry (association|council|alliance|federation)\b',
    r'\bmanufacturers?\b.*\b(association|institute|council)\b',
    r'\b(association|federation|council|institute|board)\b.*\bmanufacturers?\b',
    r'\b(checkoff|promotion board|growers association|producers association)\b',
    r'\b(growers|winegrowers|producers|farmers of|pulse growers)\b', r'\binterprofession',
    r'\bamerican petroleum institute\b', r'\bamerican chemistry council\b', r'\bcefic\b',
    r'\belectric power research institute\b', r'\bhealth effects institute\b',
    r'\bwater research foundation\b', r'\bwerf\b', r'\bpetroleum research fund\b',
    r'\bgulf of mexico research initiative\b', r'\boil and gas climate initiative\b',
    r'\bnationale genossenschaft fur die lagerung\b', r'\bnagra\b',
)

_COMPANY = _any(
    _KNOWN_COMPANY, _KNOWN_COMPANY_BARE,
    r'\b(inc|incorporated|corp|corporation|ltd|limited|llc|l\.l\.c|gmbh|kgaa|plc|pty|s\.p\.a|s\.r\.l|k\.k|oyj)\b\.?',
    r'\bco\.?,? ?ltd\b', r'\b&\s*co\b', r'\bcompany\b',
    r'(,|\s)(s\.a|sa|ag|se|a/s|asa|ab|oy|b\.v|bv|n\.v|nv|sas|spa|srl)\.?$',
    r'\b(pharmaceuticals?|chemicals? (company|group|industries)|petroleum company|oil company|'
    r'group co|holdings?|industries|technologies co|energy co)\b',
)

_FOUNDATION = _any(
    r'\bfoundation\b', r'\bfondation\b', r'\bfundacion\b', r'\bfundacao\b', r'\bfondazione\b',
    r'\bfundacio\b', r'\bstiftung\b', r'\bstiftelse', r'\bstichting\b', r'\bsaatio\b', r'\bfonden\b',
    r'\bfondet\b', r'\btrusts?\b', r'\bendowments?\b', r'\bcharit', r'\bphilanthrop', r'\bbequest\b',
    r'\bnadace\b', r'\bfundusz\b',
    r'\bfundacja\b', r'\balapitvany\b', r'\byayasan\b', r'\bvakfi\b', r'\bnadacia\b', r'\bfondazioni\b',
    r'\bligue\b', r'\bsociety\b', r'\bsallskap', r'\bselskab\b', r'\bselskap\b', r'\bgesellschaft\b',
)

_UNIVERSITY = _any(
    r'univers', r'\byliopisto', r'\buniwersytet\b', r'\buniverzit', r'\buniverza\b', r'\begyetem\b',
    r'\bpolitechnika\b', r'\bulikool\b', r'\bdaigaku\b', r'\binyuvesi\b', r'\bh\u00f8gsk', r'\bhogskulen\b',
    r'\bakademia (medyczna|wychowania|gornicz|rolnicza|techniczna|ekonomiczna)', r'\bindian institutes? of\b',
    r'\btecnologico de\b', r'\binstituto tecnologico\b', r'\bhochschule\b', r'\bhogskola\b', r'\bhogskolen\b', r'\bpolytechn', r'\bpolitecnico\b',
    r'\bpolitecnica\b', r'\binstitute of technology\b', r'\btechnische\b', r'\bcollege\b', r'\becole\b',
    r'\bschool of\b', r'\bmedical school\b', r'\bfaculty\b', r'\bescuela\b', r'\bkorkeakoulu\b',
    r'\bteknologian tutkimus\b', r'\bswiss federal institute\b', r'\beth zurich\b', r'\bepfl\b',
    r'\b(kaist|postech|unist|gist|dgist|mit|caltech|ucla|usc)\b',
    r'\b(virginia|georgia|louisiana|texas|michigan) tech\b', r'\btexas a&m\b', r'\bpenn state\b', r'\bcal poly\b',
)

_GOVERNMENT = _any(
    r'\bminist', r'\bkementerian\b', r'\bkementrian\b', r'\bbadan\b', r'\bdirektorat', r'\blembaga\b',
    r'\bhivatal\b', r'\bkormany', r'\bhukume', r'\bkurumu\b', r'\bbaskanlig', r'\btoimikunta\b',
    r'\bopetushallitus\b', r'\bakademie ved\b', r'\bakademia nauk\b', r'\bakademie der wissenschaften\b',
    r'\btudomanyos akademia\b', r'\bbilimler akademisi\b', r'\bpadome\b', r'\btaryba\b', r'\boverheid',
    r'\blandesregierung\b', r'\bregione\b', r'\bjunta de\b', r'\bconsejeria\b', r'\bconselleria\b',
    r'\bgeneralitat\b', r'\bxunta\b', r'\baxencia\b', r'\bdiputacion\b', r'\bcomunidad (de madrid|autonoma)\b',
    r'\bforu aldundia\b', r'\beusko jaurlaritza\b', r'\bgoverno\b', r'\bsecretario\b', r'\bconsejo\b',
    r'\bdepartment\b', r'\bdepartement\b', r'\bdepartamento\b', r'\bdept\b',
    r'\bagenc', r'\bagentur', r'\bagentschap\b', r'\bagentura\b', r'\bagenzia\b', r'\bagence\b',
    r'\bnational\b', r'\bnacional\b', r'\bnationale?\b', r'\bnazionale\b', r'\bnarodow',
    r'\bfederal\b', r'\bbundes', r'\bgovernment\b', r'\bgouvernement\b', r'\bgobierno\b', r'\bregering',
    r'\bprovinc', r'\bprovincie\b', r'\bprefectur', r'\bmunicipal', r'\bcity\b', r'\bcounty\b',
    r'\bstate of\b', r'\bcommonwealth\b', r'\bregion(al)?\b', r'\bcanton', r'\bkommune\b', r'\bgemeente\b',
    r'\bcouncil\b', r'\bcommission\b', r'\bkommission\b', r'\bbureau\b', r'\badministration\b',
    r'\bauthority\b', r'\bauthorities\b', r'\boffice\b', r'\bsurvey\b', r'\bservice\b', r'\bservices\b',
    r'\bdistrict\b', r'\bboard\b', r'\bdirectorate\b', r'\bsecretariat\b', r'\bstaatssekretariat\b',
    r'\bsecretaria\b', r'\bembassy\b', r'\bconsulate\b', r'\bparliament\b', r'\bcongress\b',
    r'\bmilitary\b', r'\barmy\b', r'\bnavy\b', r'\bair force\b', r'\bdefen[cs]e\b',
    r'\bpublic health\b', r'\benvironment(al)? protection\b', r'\bwater resources?\b',
    r'\bgeological\b', r'\bmeteorolog', r'\bmetrolog', r'\bstandards\b',
    r'\bkey (research and development|r&d|technologies|program|project|special|science)',
    r'\bpostdoctoral\b', r'\bpostdoc\b', r'\bfellowship\b', r'\bscholarship\b', r'\bscholar\b',
    r'\b(program|programme|programs|project|projects|plan|scheme|initiative|grant|grants|fund|funds)\b',
    r'\bacademy of sciences\b', r'\bresearch (center|centre|institute)\b', r'\binstitut\b', r'\binstituto\b',
    r'\blaborator', r'\blaboratoire\b', r'\bobservator', r'\bmuseum\b', r'\bzoo\b', r'\bpark service\b',
    r'\bsynchrotron\b', r'\buk research and innovation\b', r'\bukri\b',
    r'\bshanxi\b|\bshaanxi\b|\bguangdong\b|\bjiangsu\b|\bzhejiang\b|\bshandong\b|\bsichuan\b|\bhubei\b|\bhunan\b|'
    r'\bfujian\b|\banhui\b|\bhenan\b|\bhebei\b|\bliaoning\b|\bjilin\b|\bheilongjiang\b|\byunnan\b|\bguizhou\b|'
    r'\bguangxi\b|\bjiangxi\b|\bgansu\b|\bqinghai\b|\bxinjiang\b|\btibet\b|\bningxia\b|\binner mongolia\b|'
    r'\bhainan\b|\bbeijing\b|\bshanghai\b|\btianjin\b|\bchongqing\b|\bshenzhen\b|\bguangzhou\b|\bwuhan\b|'
    r'\bnanjing\b|\bhangzhou\b|\bxiamen\b|\bqingdao\b|\bsuzhou\b|\bningbo\b|\bdalian\b',
)

# Talent and scholar schemes are government money unless a university runs
# them ("100 Talents Program of Tongji University").
_TALENT = re.compile(r'\b(talents?|scholars?)\b')
_UNIVERSITY_RUN = re.compile(r'\b(of|at|by) (the )?[a-z .&-]*(universit|polytechnic|institute of technology)|\btsinghua\b')

# A university named for a field the company rule reads as corporate
# ("China Pharmaceutical University", "Beijing University of Chemical
# Technology") is a university, unless the name carries a legal form.
_UNIVERSITY_NAMED = re.compile(r'\buniversit')
_KNOWN_COMPANY_NAME = _any(_KNOWN_COMPANY, _KNOWN_COMPANY_BARE)
_LEGAL_FORM = re.compile(
    r'\b(inc|incorporated|corp|corporation|ltd|limited|llc|gmbh|plc|co\.?,? ?ltd|company)\b')


class _UniversityFirst:
    @staticmethod
    def search(text):
        return (_UNIVERSITY_NAMED.search(text) and not _LEGAL_FORM.search(text)
                and not _KNOWN_COMPANY_NAME.search(text))


RULES = (
    ('Foundation', _FOUNDATION_FIRST),
    ('Government', _GOVERNMENT_FIRST),
    ('Industry Nonprofit', _CORPORATE_FOUNDATION),
    ('Industry Nonprofit', _INDUSTRY_NONPROFIT),
    ('University', _UniversityFirst),
    ('Company', _COMPANY),
    ('Foundation', _FOUNDATION),
    ('University', _UNIVERSITY),
    ('Government', _GOVERNMENT),
)


def classify_by_name(name):
    """Category a funder's name points to, or ``Unknown``."""
    text = _fold(name)
    if not text:
        return UNKNOWN
    if _TALENT.search(text):
        return 'University' if _UNIVERSITY_RUN.search(text) else 'Government'
    for category, pattern in RULES:
        if pattern.search(text):
            return category
    return UNKNOWN


def fill_unknown_categories(categories, records, funder_names):
    """Give funders with no category the one their name points to.

    ``categories`` maps names to categories and ``records`` holds the
    classifications file's entries (a category string, or a dict with a
    ``category`` key); both are updated in place. Only names that are missing
    or ``Unknown`` change. Returns how many names got a category.
    """
    filled = 0
    for name in funder_names:
        if not isinstance(name, str) or not name.strip():
            continue
        if categories.get(name, UNKNOWN) not in ('', None, UNKNOWN):
            continue
        category = classify_by_name(name)
        if category == UNKNOWN:
            continue
        categories[name] = category
        record = records.get(name)
        if isinstance(record, dict):
            records[name] = {**record, 'category': category}
        else:
            records[name] = category
        filled += 1
    return filled
