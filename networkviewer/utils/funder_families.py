"""Funder families for the periodic table of funders.

The funding table page lays funders out like the periodic table: each column
(group) is a family of similar funders, ranked top to bottom by studies, and
two long "series" rows sit underneath like the lanthanides and actinides.
Each family belongs to one funder type (Government, Company, ...), so its
colour follows the type and its shade tells the families apart.

A funder's family is decided in this order:

1. ``FAMILY_MEMBERS``: names placed by hand (the largest funders).
2. ``_RULES``: words in the name, tried in order within the funder's type.
3. The type's fallback family.

Families are display groups only. They never change a funder's type.
"""
import re

# id, display name, funder type, slot: ('group', 1-18) or ('series', 1-2),
# and how many tiles the slot holds (the shape of the periodic table).
FAMILIES = [
    ('gov-science', 'National science funders', 'Government', ('group', 1), 7),
    ('gov-ministries', 'Ministries and national programs', 'Government', ('group', 2), 6),
    ('gov-environment', 'Environment agencies', 'Government', ('group', 3), 4),
    ('gov-health', 'Health agencies', 'Government', ('group', 4), 4),
    ('gov-energy-defense', 'Energy and defense', 'Government', ('group', 5), 4),
    ('gov-earth-agriculture', 'Earth, ocean and agriculture', 'Government', ('group', 6), 4),
    ('gov-eu', 'European Union', 'Government', ('group', 7), 4),
    ('co-oil-gas', 'Oil and gas', 'Company', ('group', 8), 4),
    ('co-chemicals', 'Chemicals', 'Company', ('group', 9), 4),
    ('co-consumer-pharma-agro', 'Consumer goods, pharma and agrochemicals', 'Company', ('group', 10), 4),
    ('co-tech-manufacturing', 'Tech, manufacturing and services', 'Company', ('group', 11), 4),
    ('co-utilities-water', 'Utilities and water', 'Company', ('group', 12), 4),
    ('co-mining-oil-sands', 'Mining and oil sands', 'Company', ('group', 13), 6),
    ('inp-research', 'Industry research institutes and funds', 'Industry Nonprofit', ('group', 14), 6),
    ('inp-associations', 'Trade associations', 'Industry Nonprofit', ('group', 15), 6),
    ('fdn-research', 'Research foundations and societies', 'Foundation', ('group', 16), 6),
    ('fdn-philanthropy', 'Philanthropies', 'Foundation', ('group', 17), 6),
    ('uni', 'Universities', 'University', ('group', 18), 7),
    ('gov-china-regional', 'Chinese provincial and city funders', 'Government', ('series', 1), 14),
    ('gov-other', 'Other national and regional funders', 'Government', ('series', 2), 14),
]

FAMILY_IDS = [family[0] for family in FAMILIES]
_FAMILY_TYPE = {family[0]: family[2] for family in FAMILIES}

FALLBACK_FAMILY = {
    'Government': 'gov-other',
    'Company': 'co-tech-manufacturing',
    'Industry Nonprofit': 'inp-research',
    'Foundation': 'fdn-philanthropy',
    'University': 'uni',
}

FAMILY_MEMBERS = {
    'gov-science': [
        'National Natural Science Foundation of China', 'National Science Foundation',
        'Natural Sciences and Engineering Research Council of Canada', 'Swiss National Science Foundation',
        'Australian Research Council', 'Research Grants Council, University Grants Committee',
        'Japan Society for the Promotion of Science',
    ],
    'gov-ministries': [
        "Ministry of Science and Technology of the People's Republic of China", 'Chinese Academy of Sciences',
        "Ministry of Education of the People's Republic of China",
        'National Key Research and Development Program of China', 'China Postdoctoral Science Foundation',
        'China Scholarship Council', 'Bundesministerium für Bildung und Forschung',
        'State Administration of Foreign Experts Affairs',
    ],
    'gov-environment': [
        'U.S. Environmental Protection Agency', 'Environment and Climate Change Canada', 'Environment Canada',
        'Strategic Environmental Research and Development Program',
    ],
    'gov-health': [
        'National Institute of Environmental Health Sciences', 'National Institute of General Medical Sciences',
        'National Institutes of Health', 'U.S. Department of Health and Human Services',
    ],
    'gov-energy-defense': [
        'U.S. Department of Energy', 'Biological and Environmental Research', 'U.S. Department of Defense',
        'Basic Energy Sciences', 'Office of Science',
    ],
    'gov-earth-agriculture': [
        'National Institute of Food and Agriculture', 'U.S. Geological Survey',
        'National Aeronautics and Space Administration', 'National Oceanic and Atmospheric Administration',
        'U.S. Department of Agriculture',
    ],
    'gov-eu': [
        'European Commission', 'H2020 European Research Council', 'H2020 Marie Sklodowska-Curie Actions',
        'Seventh Framework Programme', 'Horizon 2020 Framework Programme', 'European Regional Development Fund',
        'European Research Council',
    ],
    'gov-china-regional': [
        'Natural Science Foundation of Jiangsu Province', 'Fundamental Research Funds for the Central Universities',
        'Youth Innovation Promotion Association of the Chinese Academy of Sciences',
        'Science and Technology Commission of Shanghai Municipality', 'Higher Education Discipline Innovation Project',
        'Priority Academic Program Development of Jiangsu Higher Education Institutions',
    ],
    'gov-other': [
        'Agence Nationale de la Recherche', 'Natural Environment Research Council', 'Svenska Forskningsrådet Formas',
        'Norges Forskningsråd', 'Vetenskapsrådet', 'Engineering and Physical Sciences Research Council',
        'Fonds Wetenschappelijk Onderzoek', 'Nederlandse Organisatie voor Wetenschappelijk Onderzoek',
        'Centre National de la Recherche Scientifique', 'National Research Foundation of Korea',
        'Canada Research Chairs', 'Helmholtz-Gemeinschaft',
    ],
    'co-oil-gas': ['Shell', 'Exxon Mobil Corporation', 'Chevron', 'TotalEnergies', 'BP', 'Equinor'],
    'co-chemicals': ['DuPont', 'Dow Chemical Company', 'BASF', 'Chemours Company', '3M'],
    'co-consumer-pharma-agro': ['Unilever', 'AstraZeneca', 'Syngenta', 'Bayer', 'Procter and Gamble', "L'Oréal"],
    'co-tech-manufacturing': [
        'Samsung', 'Ford Motor Company', 'Agilent Technologies', 'Google', 'General Electric',
        'General Motors Corporation', 'Toyota Motor Corporation', 'Tencent',
    ],
    'co-utilities-water': [
        'Water Corporation of Western Australia', 'EPCOR Utilities Inc.', 'Hydro-Québec',
        'South Australian Water Corporation', 'Veolia', 'Southern Company', 'Idaho Power Company',
    ],
    'co-mining-oil-sands': [
        'Syncrude Canada Ltd.', 'Suncor Energy Inc.', 'Canadian Natural Resources Limited', 'BHP', 'Rio Tinto',
        'Teck Resources Limited', 'Imperial Oil Limited',
    ],
    'inp-research': [
        'Gulf of Mexico Research Initiative', 'Health Effects Institute', 'Electric Power Research Institute',
        'American Chemical Society Petroleum Research Fund', 'Energy Biosciences Institute',
        'Coordinating Research Council', 'Semiconductor Research Corporation',
    ],
    'inp-associations': [
        'European Chemical Industry Council', 'American Chemistry Council',
        'European Federation of Pharmaceutical Industries and Associations', 'Concawe',
        'International Copper Association', 'International Zinc Association',
        'Nickel Producers Environmental Research Association', 'American Petroleum Institute',
    ],
    'fdn-research': [
        'Deutsche Forschungsgemeinschaft', 'Basic and Applied Basic Research Foundation of Guangdong Province',
        'Canada Foundation for Innovation', 'Austrian Science Fund', 'Alexander von Humboldt-Stiftung',
        'Royal Society', 'Water Research Foundation',
    ],
    'fdn-philanthropy': [
        'Alfred P. Sloan Foundation', 'Bill and Melinda Gates Foundation', 'Gordon and Betty Moore Foundation',
        'Villum Fonden', 'Knut och Alice Wallenbergs Stiftelse', 'Wellcome Trust', 'Environmental Defense Fund',
    ],
}

_MEMBER_FAMILY = {
    name.casefold(): family_id
    for family_id, names in FAMILY_MEMBERS.items()
    for name in names
}

_CHINA_REGIONS = (
    'anhui|beijing|chongqing|fujian|gansu|guangdong|guangxi|guangzhou|guizhou|hainan|hebei|heilongjiang|'
    'henan|hubei|hunan|inner mongolia|jiangsu|jiangxi|jilin|liaoning|ningxia|qinghai|shaanxi|shandong|'
    'shanghai|shanxi|shenzhen|sichuan|tianjin|tibet|xinjiang|yunnan|zhejiang|wuhan|nanjing|hangzhou|'
    'xiamen|qingdao|suzhou|dalian|ningbo|chengdu|xi\'an'
)

# (type, family, pattern), tried in order.
_RULES = [
    ('Government', 'gov-eu', r'\beuropean (commission|union|research council|regional)|horizon 20|\bh2020\b|'
                             r'framework programme|marie (sk|curie)|\berc\b'),
    ('Government', 'gov-china-regional', rf'\b({_CHINA_REGIONS})\b|provinc|municipal'),
    ('Government', 'gov-health', r'health|medical|medicine|\bnih\b|cancer|disease|\bniehs\b'),
    ('Government', 'gov-environment', r'environment|umwelt|ecolog|pollution|\bepa\b|climate|conservation'),
    ('Government', 'gov-energy-defense', r'energy|defen[cs]e|army|navy|naval|air force|nuclear|darpa|military'),
    ('Government', 'gov-earth-agriculture', r'geolog|ocean|marine|agricultur|food|forest|fisher|aeronautic|space|'
                                            r'meteorolog|water resources|survey'),
    ('Government', 'gov-ministries', r'minist|bundesministerium|national (key )?'
                                     r'(research and development|basic research) program|academy of sciences|'
                                     r'scholarship|postdoctoral|department of|state key'),
    ('Government', 'gov-science', r'science foundation|research council|research foundation|science fund|'
                                  r'promotion of science|forschungsr|research agency'),
    ('Company', 'co-mining-oil-sands', r'mining|minerals|metals|resources|oil sands|rio tinto|\bbhp\b|\bteck\b|'
                                       r'glencore|\bvale\b|anglo american|syncrude|suncor'),
    ('Company', 'co-oil-gas', r'\boil\b|petro|\bgas\b|shell|exxon|chevron|\bbp\b|total|equinor|statoil|\beni\b|'
                              r'conocophillips|sinopec|petrochina|cnooc|aramco|hess|anadarko|encana|enbridge|'
                              r'cheniere|williams|pipeline|lng'),
    ('Company', 'co-chemicals', r'chemi|\bbasf\b|\bdow\b|dupont|chemours|\b3m\b|solvay|arkema|evonik|covestro|'
                                r'clariant|lanxess|huntsman|celanese|albemarle|daikin|asahi'),
    ('Company', 'co-consumer-pharma-agro', r'unilever|procter|l.or[eé]al|nestl|pharma|astrazeneca|pfizer|novartis|'
                                           r'roche|sanofi|glaxo|\bgsk\b|merck|bayer|syngenta|monsanto|corteva|'
                                           r'johnson|colgate|henkel|danone|coca|pepsi|food|beverage|cosmetic'),
    ('Company', 'co-utilities-water', r'water|utilit|\bpower\b|hydro|veolia|suez|engie|edison|electricit|'
                                      r'energy company|grid'),
    ('Industry Nonprofit', 'inp-associations', r'association|council|federation|coalition|board|alliance|'
                                               r'producers|concawe|cefic|incorporated|chamber|society of'),
    ('Foundation', 'fdn-research', r'research|science|scien|wissenschaft|forschung|innovation|technolog|academy|'
                                   r'society|association|institut|fonds national|fund for'),
]
_COMPILED_RULES = [(kind, family, re.compile(pattern, re.IGNORECASE)) for kind, family, pattern in _RULES]


def funder_family(name, funder_type):
    """Family id for a funder of the given type, or None for an unknown type."""
    family = _MEMBER_FAMILY.get(str(name or '').casefold())
    if family and _FAMILY_TYPE[family] == funder_type:
        return family
    if funder_type not in FALLBACK_FAMILY:
        return None
    for kind, family, pattern in _COMPILED_RULES:
        if kind == funder_type and pattern.search(str(name or '')):
            return family
    return FALLBACK_FAMILY[funder_type]


# Short "element symbols". Names not listed get an acronym (see funder_symbol).
SYMBOLS = {
    'National Natural Science Foundation of China': 'NSFC', 'National Science Foundation': 'NSF',
    'U.S. Environmental Protection Agency': 'EPA', 'U.S. Department of Energy': 'DOE',
    'Exxon Mobil Corporation': 'XOM', 'European Chemical Industry Council': 'Cefic',
    'Health Effects Institute': 'HEI', 'Electric Power Research Institute': 'EPRI',
    'Gulf of Mexico Research Initiative': 'GoMRI', 'American Chemistry Council': 'ACC',
    'Deutsche Forschungsgemeinschaft': 'DFG', 'National Institute of Environmental Health Sciences': 'NIEHS',
    'Chinese Academy of Sciences': 'CAS', 'Natural Sciences and Engineering Research Council of Canada': 'NSERC',
    'American Chemical Society Petroleum Research Fund': 'PRF', 'Shell': 'Sh', 'Chevron': 'Cv', 'Samsung': 'Sm',
    'DuPont': 'Dp', 'TotalEnergies': 'Te', 'Dow Chemical Company': 'Dw', 'Ford Motor Company': 'Fd',
    'Unilever': 'Ul', 'BASF': 'Bf', 'Chemours Company': 'Cm', 'AstraZeneca': 'Az', 'Syngenta': 'Sy',
    'Bayer': 'By', 'Agilent Technologies': 'Ag', 'Google': 'Gg', 'BHP': 'Bh', 'Rio Tinto': 'Rt',
    'Teck Resources Limited': 'Tk', 'Syncrude Canada Ltd.': 'Sc', 'Suncor Energy Inc.': 'Su',
    'Canadian Natural Resources Limited': 'Cn', 'Hydro-Québec': 'Hq', 'EPCOR Utilities Inc.': 'Ep',
    'Water Corporation of Western Australia': 'Wc', 'South Australian Water Corporation': 'Sa', 'Concawe': 'Cw',
    'Wellcome Trust': 'Wt', 'Villum Fonden': 'Vf', 'Royal Society': 'RS', 'Alfred P. Sloan Foundation': 'Sl',
    'Bill and Melinda Gates Foundation': 'Gf', 'Gordon and Betty Moore Foundation': 'Mo',
    'Knut och Alice Wallenbergs Stiftelse': 'Kaw', 'Alexander von Humboldt-Stiftung': 'Hb',
    'Austrian Science Fund': 'FWF', 'Canada Foundation for Innovation': 'CFI', 'Energy Biosciences Institute': 'EBI',
    'Coordinating Research Council': 'CRC', 'International Copper Association': 'Cu',
    'International Zinc Association': 'Zn', 'European Federation of Pharmaceutical Industries and Associations': 'EFPIA',
    'Central University Basic Research Fund of China': 'CUBR',
    'State Key Laboratory of Urban Water Resource and Environment, Harbin Institute of Technology': 'HIT',
    'University of Queensland': 'UQ', 'Eidgenössische Technische Hochschule Zürich': 'ETH',
    'Tsinghua University': 'Th', 'Nanjing University': 'Nj', 'Carnegie Mellon University': 'CMU',
    'Research Grants Council, University Grants Committee': 'RGC', 'Japan Society for the Promotion of Science': 'JSPS',
    'Swiss National Science Foundation': 'SNSF', 'Australian Research Council': 'ARC',
    "Ministry of Science and Technology of the People's Republic of China": 'MOST',
    "Ministry of Education of the People's Republic of China": 'MOE',
    'National Key Research and Development Program of China': 'NKRD', 'China Postdoctoral Science Foundation': 'CPSF',
    'China Scholarship Council': 'CSC', 'Environment and Climate Change Canada': 'ECCC', 'Environment Canada': 'EnvC',
    'Strategic Environmental Research and Development Program': 'SERDP',
    'National Institute of General Medical Sciences': 'NIGMS', 'National Institutes of Health': 'NIH',
    'U.S. Department of Health and Human Services': 'HHS', 'Biological and Environmental Research': 'BER',
    'U.S. Department of Defense': 'DoD', 'Basic Energy Sciences': 'BES',
    'National Institute of Food and Agriculture': 'NIFA', 'U.S. Geological Survey': 'USGS',
    'National Aeronautics and Space Administration': 'NASA', 'National Oceanic and Atmospheric Administration': 'NOAA',
    'European Commission': 'EC', 'H2020 European Research Council': 'H2ERC', 'European Research Council': 'ERC',
    'H2020 Marie Sklodowska-Curie Actions': 'MSCA', 'Seventh Framework Programme': 'FP7',
    'Basic and Applied Basic Research Foundation of Guangdong Province': 'GDBR',
    'Natural Science Foundation of Jiangsu Province': 'JSNSF',
    'Science and Technology Commission of Shanghai Municipality': 'STCSM',
    'Natural Science Foundation of Guangdong Province': 'GDNSF', 'Natural Science Foundation of Zhejiang Province': 'ZJNSF',
    'Guangdong Province': 'GD', 'Science, Technology and Innovation Commission of Shenzhen Municipality': 'SZSTI',
    'Natural Science Foundation of Beijing Municipality': 'BJNSF', 'Natural Science Foundation of Shandong Province': 'SDNSF',
    'Guangdong Science and Technology Department': 'GDSTD',
    'Priority Academic Program Development of Jiangsu Higher Education Institutions': 'PAPD',
    'Government of Jiangsu Province': 'JS', 'Fundamental Research Funds for the Central Universities': 'FRFCU',
    'Youth Innovation Promotion Association of the Chinese Academy of Sciences': 'YIPA',
    'Higher Education Discipline Innovation Project': '111', 'Agence Nationale de la Recherche': 'ANR',
    'Natural Environment Research Council': 'NERC', 'Bundesministerium für Bildung und Forschung': 'BMBF',
    'Svenska Forskningsrådet Formas': 'Fm', 'Norges Forskningsråd': 'RCN', 'Vetenskapsrådet': 'VR',
    'Engineering and Physical Sciences Research Council': 'EPSRC', 'Ministerio de Economía y Competitividad': 'MINECO',
    'Fonds Wetenschappelijk Onderzoek': 'FWO', 'Ministerio de Ciencia e Innovación': 'MICINN',
    'Nederlandse Organisatie voor Wetenschappelijk Onderzoek': 'NWO',
    'Centre National de la Recherche Scientifique': 'CNRS', 'National Research Foundation of Korea': 'NRF',
    'Canada Research Chairs': 'CRCh', 'Government of Canada': 'GoC', 'Helmholtz-Gemeinschaft': 'HGF',
    'Bundesamt für Umwelt': 'BAFU', 'Second Tibetan Plateau Scientific Expedition and Research Program': 'STEP',
}

_SMALL_WORDS = {
    'of', 'the', 'and', 'for', 'de', 'du', 'des', 'la', 'le', 'les', 'für', 'und', 'in', 'on', 'der', 'di', 'e',
    'et', 'del', 'van', 'voor', 'och', 'a', 'an', 'at', 'to',
}


def funder_symbol(name):
    """A short symbol for a funder: a hand-made one, its acronym, or two letters."""
    name = str(name or '').strip()
    if name in SYMBOLS:
        return SYMBOLS[name]
    bracketed = re.search(r'\(([A-Z][A-Za-z0-9&]{1,6})\)', name)
    if bracketed:
        return bracketed.group(1)
    words = [word for word in re.split(r'[\s,/\-–]+', name) if word and word.casefold() not in _SMALL_WORDS]
    letters = ''.join(word[0] for word in words if word[0].isalnum())
    if len(letters) >= 2:
        return letters[:5].upper()
    letters = re.sub(r'[^A-Za-z0-9]', '', name)
    return (letters[:1].upper() + letters[1:2].lower()) if letters else '?'


def build_funder_families(funders):
    """Group funders into families for the periodic table.

    ``funders`` is an iterable of (name, studies, funder_type), any order.
    Returns one dict per family in FAMILIES order: its id, name, type, slot
    (kind and position), size (tiles in its slot), how many funders and
    studies it holds, and all its members, largest first. Each member has
    its name, studies, rank among all funders (1 = most studies) and a
    symbol that no other shown tile uses.
    """
    ordered = sorted(
        ((str(name), int(studies), funder_type) for name, studies, funder_type in funders),
        key=lambda row: (-row[1], row[0].casefold()),
    )
    members = {family_id: [] for family_id in FAMILY_IDS}
    for rank, (name, studies, funder_type) in enumerate(ordered, start=1):
        family = funder_family(name, funder_type)
        if family:
            members[family].append({'name': name, 'studies': studies, 'rank': rank})

    used = set()
    families = []
    for family_id, family_name, funder_type, (slot_kind, position), size in FAMILIES:
        rows = members[family_id]
        for index, row in enumerate(rows):
            symbol = funder_symbol(row['name'])
            if index < size:
                base, suffix = symbol, 2
                while symbol.casefold() in used:
                    symbol = f'{base}{suffix}'
                    suffix += 1
                used.add(symbol.casefold())
            row['symbol'] = symbol
        families.append({
            'id': family_id,
            'name': family_name,
            'type': funder_type,
            'slot': slot_kind,
            'position': position,
            'size': size,
            'funders': len(rows),
            'studies': sum(row['studies'] for row in rows),
            'members': rows,
        })
    return families
