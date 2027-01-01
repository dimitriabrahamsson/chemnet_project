"""Merge names that mean the same chemical or the same group of chemicals.

Papers write one thing many ways: "PCB", "PCBs", "polychlorinated biphenyl"
and "polychlorinated biphenyls"; "PFAS", "perfluoroalkyl" and
"perfluoroalkyl acids"; "MeHg" and "methylmercury"; "PFOA" and its anion
"perfluorooctanoate". The text mining kept each spelling as its own chemical,
so lists and charts showed them side by side as if they were different.

``learn_chemical_synonyms`` reads every study's chemical list once at startup
and decides which names belong together:

1. Group names: every search term of a class in ``chemical_classes`` (and the
   extra terms in ``GROUP_SYNONYMS``) becomes the class name, e.g. "PFAS".
2. Acronyms written next to their full name in abstracts ("polycyclic
   aromatic hydrocarbons (PAHs)"), hand-checked in ``ACRONYMS``.
3. Spelling variants: case, spaces and hyphens ("short chain" / "short-chain"),
   British spellings ("sulphate") and "poly(vinyl chloride)" brackets.
4. Plurals ("PCB" / "PCBs", "fatty acid" / "fatty acids"). A plural is kept
   apart when the singular is one compound and the plural a class ("phenol"
   is one compound, "phenols" many), unless the singular is a class word
   (``CLASS_WORDS``). Short acronyms merge only when listed in
   ``SHORT_PLURALS``, because "DBP" (dibutyl phthalate) and "DBPs"
   (disinfection byproducts) differ.
5. An acid and its anion with the same InChIKey skeleton ("perfluorooctanoic
   acid" / "perfluorooctanoate") share one key. Inorganic acids stay apart
   from their ions (nitric acid and nitrate behave differently in air).

``canonical_entry`` then maps each ``(name, key)`` to the merged name and key.
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from .chemical_classes import CHEMICAL_CLASSES


def _names(text):
    return [item.strip() for item in text.split('|') if item.strip()]


# Canonical name of each class in chemical_classes.py, then extra ways of
# writing the class that are not search terms there.
CLASS_CANONICAL = {
    'siloxanes': 'siloxanes',
    'pfas': 'pfas',
    'pahs': 'pahs',
    'pcbs': 'pcbs',
    'pbdes': 'pbdes',
    'dioxins': 'dioxins',
    'phthalates': 'phthalates',
    'bisphenols': 'bisphenols',
    'parabens': 'parabens',
    'opes': 'opes',
    'neonicotinoids': 'neonicotinoids',
    'pyrethroids': 'pyrethroids',
    'chlorinated_paraffins': 'chlorinated paraffins',
    'thms': 'trihalomethanes',
    'haas': 'haloacetic acids',
    'nitrosamines': 'nitrosamines',
}

GROUP_SYNONYMS = {
    'pfas': _names(
        'per- and polyfluoroalkyl substance|poly- and perfluoroalkyl substances|'
        'perfluoroalkyl and polyfluoroalkyl substances|polyfluoroalkyl and perfluoroalkyl substances|'
        'perfluorinated alkyl substances|polyfluorinated alkyl substances|'
        'perfluoroalkyl substance|polyfluoroalkyl substance|perfluoroalkyl acid|'
        'perfluorinated acids|perfluorinated alkyl acids|perfluorinated alkyl|polyfluorinated alkyl|'
        'poly-fluoroalkyl|fluoroalkyl|perfluorinated chemicals|perfluorinated compound|'
        'polyfluorinated compounds|perfluoroalkyl compounds|polyfluoroalkyl compounds|'
        'perfluoroalkyl chemicals|polyfluoroalkyl acids|perfluorinated substances'
    ),
    'pahs': _names(
        'polyaromatic hydrocarbon|polynuclear aromatic hydrocarbon|polycyclic aromatic hydrocarbons (pahs)'
    ),
    'pcbs': _names('polychlorobiphenyls|polychlorobiphenyl|polychlorinated biphenyls (pcbs)'),
    'pbdes': _names(
        'polybromodiphenyl ethers|polybromodiphenyl ether|brominated diphenyl ethers|'
        'brominated diphenyl ether|bdes'
    ),
    'dioxins': _names(
        'polychlorinated dibenzo-p-dioxin|polychlorinated dibenzo-p-dioxins and furans|'
        'polychlorinated dibenzodioxins and dibenzofurans|polychlorinated dibenzodioxins/furans|'
        'polychlorinated dibenzo-p-dioxin and dibenzofuran|polychlorinated dibenzo-p-dioxins and -furans|'
        'polychlorinated dibenzodioxins|pcdd/pcdf|pcdd/pcdfs|pcdd/fs'
    ),
    'phthalates': _names('phthalic acid ester|phthalate ester'),
    'opes': _names(
        'organophosphate esters|organophosphate ester|organophosphorus flame retardants|'
        'organophosphate flame retardants|organophosphorus esters|ope|opfrs|opfr'
    ),
}

# Subgroups and other groups that are not classes in chemical_classes.py.
# The first name is the one kept.
NAMED_GROUPS = [
    _names('pfcas|pfca|perfluorocarboxylic acids|perfluoroalkyl carboxylic acids|perfluorocarboxylates|'
           'perfluoroalkyl carboxylates|perfluorinated carboxylic acids|perfluorinated carboxylates|'
           'perfluorocarboxylate|perfluoroalkyl carboxylic acid|perfluorocarboxylic acid'),
    _names('pfsas|pfsa|perfluoroalkyl sulfonates|perfluoroalkyl sulfonic acids|perfluorosulfonates|'
           'perfluorinated sulfonates|perfluoroalkane sulfonates|perfluoroalkyl sulfonate|'
           'perfluoroalkane sulfonic acids|perfluorinated sulfonic acids'),
    _names('ftohs|ftoh|fluorotelomer alcohols|fluorotelomer alcohol'),
    _names('pbdd/fs|pbdds|pbdd|polybrominated dibenzo-p-dioxins|polybrominated dibenzo-p-dioxins and dibenzofurans'),
    _names('pbbs|polybrominated biphenyls|polybrominated biphenyl'),
    _names('pcns|polychlorinated naphthalenes'),
    _names('hbcds|hbcdd|hbcd|hexabromocyclododecanes|hexabromocyclododecane'),
    _names('hchs|hch|hexachlorocyclohexanes'),
    _names('ddts|dichlorodiphenyltrichloroethanes|dichloro-diphenyl-trichloroethanes|dichlorodiphenyl trichloroethanes'),
    _names('scfas|scfa|short-chain fatty acids|short-chain fatty acid|short chain fatty acids'),
    _names('mcfas|medium-chain fatty acids'),
    _names('pufas|pufa|polyunsaturated fatty acids|polyunsaturated fatty acid'),
    _names('mufas|mufa|monounsaturated fatty acids|monounsaturated fatty acid'),
    _names('sfas|saturated fatty acids'),
    _names('ufas|ufa|unsaturated fatty acids'),
    _names('vfas|vfa|volatile fatty acids|volatile fatty acid'),
    _names('fatty acids|fatty acid|fas'),
    _names('fames|fame|fatty acid methyl esters|fatty acid methyl ester'),
    _names('plfas|plfa|phospholipid fatty acids'),
    _names('free amino acids|faas'),
    _names('nitrogen oxides|nitrogen oxide|nox'),
    _names('sulfur oxides|sox'),
    _names('cfcs|cfc|chlorofluorocarbons|chlorofluorocarbon'),
    _names('hfcs|hfc|hydrofluorocarbons|hydrofluorocarbon'),
    _names('hcfcs|hydrochlorofluorocarbons'),
    _names('haloacetonitriles|hans'),
    _names('haloacetamides|hams'),
    _names('halonitromethanes|hnms'),
    _names('halobenzoquinones|hbqs'),
    _names('microcystins|mcs|microcystin'),
    _names('hydrocarbons|hydrocarbon|hcs'),
    _names('organochlorines|organochlorine|ocs'),
    _names('organophosphates|organophosphate|ops'),
    _names('organosulfates|oss'),
    _names('glucosinolates|glucosinolate|gsls|gsl|gls'),
    _names('isothiocyanates|itcs'),
    _names('thyroid hormones|thyroid hormone|ths'),
    _names('triglycerides|triglyceride|tgs'),
    _names('triacylglycerols|triacylglycerol|tags|tag'),
    _names('phospholipids|pls'),
    _names('proanthocyanidins|proanthocyanidin|pacs'),
    _names('anthocyanins|anthocyanin|acns'),
    _names('aflatoxins|afs'),
    _names('chlorobenzenes|cbzs'),
    _names('dicarboxylic acids|dcas'),
    _names('transition metal dichalcogenides|tmds'),
    _names('naphthenic acids|nas'),
    _names('polyhydroxyalkanoates|phas'),
    _names('chlorinated polycyclic aromatic hydrocarbons|cipahs'),
    _names('chlorinated paraffins|cps'),
    _names('n-heterocyclic carbenes|n-heterocyclic carbene|nhcs|nhc'),
]

# Acronym -> full name, from "full name (ACRONYM)" in the abstracts, checked
# by hand. Ambiguous ones are left out on purpose: DBP (dibutyl phthalate or
# disinfection byproducts), DON (deoxynivalenol or dissolved organic nitrogen),
# MgO, Mo, Cr, Phe, PAA, TCA, NP, FTO, ALA, CLA, LDPE/HDPE (kinds of
# polyethylene) and SRFA (one reference fulvic acid).
ACRONYMS = {
    'no': 'nitric oxide', 'no2': 'nitrogen dioxide', 'mehg': 'methylmercury',
    'mmhg': 'monomethylmercury', 'monomethylmercury': 'methylmercury', 'methyl mercury': 'methylmercury',
    'mda': 'malondialdehyde', 'mb': 'methylene blue', 'fh': 'ferrihydrite',
    'dpph': '2,2-diphenyl-1-picrylhydrazyl', 'zno': 'zinc oxide', 'cuo': 'copper oxide',
    'ceo2': 'cerium oxide', 'cao': 'calcium oxide', 'nio': 'nickel oxide', 'co3o4': 'cobalt oxide',
    'sno2': 'tin oxide', 'wo3': 'tungsten oxide', 'cds': 'cadmium sulfide', 'cdte': 'cadmium telluride',
    'fe3o4': 'magnetite', 'gamma-fe2o3': 'maghemite', 'cofe2o4': 'cobalt ferrite',
    'acn': 'acetonitrile', 'nap': 'naphthalene', 'naph': 'naphthalene', 'chol': 'cholesterol',
    'peg': 'polyethylene glycol', 'pdms': 'polydimethylsiloxane', 
    'pp': 'polypropylene', 'pvc': 'polyvinyl chloride', 'poly(vinyl chloride)': 'polyvinyl chloride',
    'pet': 'polyethylene terephthalate', 'pvp': 'polyvinylpyrrolidone', 'pei': 'polyethylenimine',
    'polyethyleneimine': 'polyethylenimine', 'pla': 'polylactic acid', 'pam': 'polyacrylamide',
    'paam': 'polyacrylamide', 'pva': 'polyvinyl alcohol', 'pvdf': 'polyvinylidene fluoride',
    'poly(vinylidene difluoride)': 'polyvinylidene fluoride', 'ptfe': 'polytetrafluoroethylene',
    'pcl': 'polycaprolactone', 'ppy': 'polypyrrole', 'pani': 'polyaniline', 'pda': 'polydopamine',
    'psf': 'polysulfone', 'phb': 'polyhydroxybutyrate', 'peo': 'polyethylene oxide',
    'pamam': 'polyamidoamine', 'pll': 'poly-l-lysine', 'pacl': 'polyaluminum chloride',
    'eva': 'ethylene vinyl acetate', 'sbr': 'styrene-butadiene rubber', 'pasp': 'polyaspartic acid',
    'sds': 'sodium dodecyl sulfate', 'pms': 'peroxymonosulfate', 'pds': 'peroxydisulfate',
    'cip': 'ciprofloxacin', 'tet': 'tetracycline', 'cpf': 'chlorpyrifos', 'imi': 'imidacloprid',
    'imd': 'imidacloprid', 'dha': 'docosahexaenoic acid', 'ara': 'arachidonic acid',
    'cga': 'chlorogenic acid', 'hap': 'hydroxyapatite', 'g-c3n4': 'graphitic carbon nitride',
    'bps': 'bisphenol s', 'tma': 'trimethylamine', 'dms': 'dimethyl sulfide', 'mea': 'monoethanolamine',
    'dbdpe': 'decabromodiphenyl ethane', 'ibp': 'ibuprofen', 'dep': 'diethyl phthalate',
    'dmp': 'dimethyl phthalate', 'dnbp': 'di-n-butyl phthalate', 'mbzp': 'monobenzyl phthalate',
    'tbt': 'tributyltin', 'tpt': 'triphenyltin', 'zen': 'zearalenone', 'zea': 'zearalenone',
    'stz': 'streptozotocin', '4-cp': '4-chlorophenol', '2-cp': '2-chlorophenol', '4-np': '4-nitrophenol',
    '1-np': '1-nitropyrene', 'mc-lr': 'microcystin-lr', 'dtt': 'dithiothreitol', 'meja': 'methyl jasmonate',
    'res': 'resveratrol', 'rhb': 'rhodamine b', 'pcp': 'pentachlorophenol', 'cis-dce': 'cis-1,2-dichloroethene',
    'cdce': 'cis-1,2-dichloroethene', 'dcm': 'dichloromethane', 'dcf': 'diclofenac',
    'nadh': 'nicotinamide adenine dinucleotide', 'nadph': 'nicotinamide adenine dinucleotide phosphate',
    'vtg': 'vitellogenin', 'ige': 'immunoglobulin e', 'ito': 'indium tin oxide', 'hfo': 'hydrous ferric oxide',
    'hbn': 'boron nitride', 'bht': 'butylated hydroxytoluene', 've': 'vitamin e',
    'fitc': 'fluorescein isothiocyanate', 'polyp': 'polyphosphate', 'tht': 'thioflavin t',
    'dphp': 'diphenyl phosphate', 'chcl': 'choline chloride', 'dmaa': 'dimethylarsinic acid',
    'van': 'vancomycin', 'dbt': 'dibenzothiophene', 'mlt': 'melatonin', 'sic': 'silicon carbide',
    'myr': 'myricetin', 'gssg': 'oxidized glutathione', 'dmc': 'dimethyl carbonate',
    'semet': 'selenomethionine', 'mva': 'mevalonate', 'ehdpp': '2-ethylhexyl diphenyl phosphate',
    'ampa': 'aminomethylphosphonic acid', 'nnn': "n'-nitrosonornicotine", 'nob': 'nobiletin',
    'so3': 'sulfur trioxide', 'dfob': 'desferrioxamine b', 'hbb': 'hexabromobenzene', 'brc': 'brown carbon',
    'tsh': 'thyroid-stimulating hormone', 'tbp': 'tributyl phosphate', 'ctc': 'chlortetracycline',
    'dcaa': 'dichloroacetic acid', 'lpg': 'liquefied petroleum gas', 'rox': 'roxarsone',
    'amx': 'amoxicillin', 'enr': 'enrofloxacin', 'smt': 'sulfamethazine', 'dex': 'dexamethasone',
    'pte': 'pterostilbene', 'pts': 'pterostilbene', 'asb': 'arsenobetaine', 'ipu': 'isoproturon',
    'bbr': 'berberine', 'opd': 'o-phenylenediamine', 'mpd': 'm-phenylenediamine', 'maa': 'methacrylic acid',
    'bivo4': 'bismuth vanadate', 'cca': 'chromated copper arsenate', '2-ap': '2-acetyl-1-pyrroline',
    'pbt': 'pentabromotoluene', 'mvk': 'methyl vinyl ketone', 'mcb': 'monochlorobenzene',
    'app': 'ammonium polyphosphate', 'lpc': 'lysophosphatidylcholine', 'dnp': '2,4-dinitrophenol',
    'avm': 'avermectin', 'tfs': 'theaflavins', 'tcb': '1,2,4-trichlorobenzene', 'dnan': '2,4-dinitroanisole',
    'xos': 'xylooligosaccharides', 'pbeb': 'pentabromoethylbenzene', 'cyn': 'cylindrospermopsin',
    'hoi': 'hypoiodous acid', 'gma': 'glycidyl methacrylate', 'cpt': 'camptothecin', 'aln': 'aluminum nitride',
    'poms': 'polyoxometalates', 'brs': 'brassinosteroids', 'dpg': '1,3-diphenylguanidine',
    'acv': 'acyclovir', 'cpc': 'cetylpyridinium chloride', 'dbcm': 'dibromochloromethane',
    'teta': 'triethylenetetramine', 'dmy': 'dihydromyricetin', 'snp': 'sodium nitroprusside',
    'cta': 'cellulose triacetate', 'azas': 'azaspiracids', 'fqs': 'fluoroquinolones',
    'ppix': 'protoporphyrin ix', 'ctxs': 'ciguatoxins', 'dcd': 'dicyandiamide', '3-nt': '3-nitrotyrosine',
    'tdi': 'toluene diisocyanate', 'nto': '3-nitro-1,2,4-triazol-5-one', 'bdmc': 'bisdemethoxycurcumin',
    'ctac': 'cetyltrimethylammonium chloride', 'bacs': 'benzalkonium chlorides', 'pica': 'picolinic acid',
    'zif-8': 'zeolitic imidazolate framework-8', 'pz': 'piperazine', 'eda': 'ethylenediamine',
    'dp': 'dechlorane plus', 'ptx': 'paclitaxel', 'ast': 'astaxanthin', 'tbm': 'bromoform',
    'alg': 'sodium alginate', 'srp': 'soluble reactive phosphorus', 'ddp': 'cisplatin',
    '6ppd-q': '6ppd-quinone', '6ppdq': '6ppd-quinone',
    # Kept by hand after the 11-journal rebuild (Jan 2027) diluted their share
    # of definitions below the script's threshold.
    '6ppd': "n-(1,3-dimethylbutyl)-n'-phenyl-p-phenylenediamine", 'ppds': 'p-phenylenediamines',
    'etbe': 'ethyl tert-butyl ether', 'doss': 'dioctyl sodium sulfosuccinate',
    'biocl': 'bismuth oxychloride', 'tol': 'toluene', 'osa': 'octenyl succinic anhydride',
    'hpts': '8-hydroxypyrene-1,3,6-trisulfonic acid',
}

# More acronyms found by scripts/build_chemical_acronyms.py in how abstracts
# define them ("perfluorooctanoic acid (PFOA)"). ``ACRONYMS`` above wins where
# both list one; ``ACRONYM_BLOCKLIST`` drops a found pair that is wrong.
_FOUND_ACRONYMS_FILE = Path(__file__).resolve().parents[2] / 'data' / 'chemical_acronyms.json'


def _load_found_acronyms():
    try:
        found = json.loads(_FOUND_ACRONYMS_FILE.read_text())
    except (OSError, ValueError):
        return {}, {}
    pairs = {short: entry['full'] for short, entry in found.items() if isinstance(entry, dict)}
    spellings = {short: entry['acronym'] for short, entry in found.items() if isinstance(entry, dict)}
    definitions = {short: entry.get('definitions', 0) for short, entry in found.items() if isinstance(entry, dict)}
    return pairs, spellings, definitions


FOUND_ACRONYMS, ACRONYM_SPELLINGS, ACRONYM_DEFINITIONS = _load_found_acronyms()

# An acronym defined this often in abstracts is merged with its full name
# even when the text mining looked the acronym up as another compound
# ("1,4-DCB" as 1,4-dichlorobutane): the lookup of short names is a guess.
TRUSTED_DEFINITIONS = 5

# Acronyms that mean more than one chemical in these journals, that the
# text mining matched to another compound, or that are element symbols or
# everyday words. Never merged, never shown after a full name.
ACRONYM_BLOCKLIST = frozenset(_names(
    'dbp|dbps|don|mgo|mo|cr|phe|paa|tca|np|nps|fto|ala|cla|ldpe|hdpe|srfa|pu|lys|4-np|lis|tol|cur|que|'
    'pvk|go|ope|pp|pe|ps|pa|pc|mp|mps|pm|om|oc|ec|bc|dom|nom|doc|toc|sd|cd|md|ms|ts|tn|tp|dr|ca|ce|'
    'pet|tag|tags|dha|ara|eda|app|ast|pte|pts|res|van|dp|ptx|alg|srp|cps|nas|cbz|atz|4-cp|2-cp|1-np|'
    'ln2|1-naph|thm4|2,3,5,6-pcb|epa|ng|sam|abs|imp|dim|tco|tec|ber|azo'
))

# How the classes in chemical_classes.py are shown. Other classes and
# hand-made groups are shown by their name alone ("Dioxins").
CLASS_DISPLAY = {
    'pfas': ('per- and polyfluoroalkyl substances', 'pfas'),
    'pahs': ('polycyclic aromatic hydrocarbons', 'pahs'),
    'pcbs': ('polychlorinated biphenyls', 'pcbs'),
    'pbdes': ('polybrominated diphenyl ethers', 'pbdes'),
    'opes': ('organophosphate esters', 'opes'),
    'trihalomethanes': ('trihalomethanes', 'thms'),
    'haloacetic acids': ('haloacetic acids', 'haas'),
}

# An acronym is shown after the full name only when papers use it as a name
# in at least this share of the chemical's studies, so rare ones such as
# "ETH" for ethylene stay out (the names are still merged). Element symbols
# are always shown: "Carbon (C)".
MIN_ACRONYM_SHARE = 0.05


# Element symbols and their names: "Zn" is shown as "Zinc (Zn)". Merged only
# where the text mining gave both the same InChIKey (or found none for the
# name, as for "gold"), so "CO" (carbon monoxide) never becomes cobalt.
ELEMENT_NAMES = dict(item.split(':') for item in _names(
    'h:hydrogen|li:lithium|be:beryllium|b:boron|c:carbon|n:nitrogen|o:oxygen|f:fluorine|na:sodium|'
    'mg:magnesium|al:aluminum|si:silicon|p:phosphorus|s:sulfur|cl:chlorine|k:potassium|ca:calcium|'
    'sc:scandium|ti:titanium|v:vanadium|cr:chromium|mn:manganese|fe:iron|co:cobalt|ni:nickel|cu:copper|'
    'zn:zinc|ga:gallium|ge:germanium|as:arsenic|se:selenium|br:bromine|rb:rubidium|sr:strontium|'
    'y:yttrium|zr:zirconium|nb:niobium|mo:molybdenum|ru:ruthenium|rh:rhodium|pd:palladium|ag:silver|'
    'cd:cadmium|in:indium|sn:tin|sb:antimony|te:tellurium|i:iodine|cs:cesium|ba:barium|la:lanthanum|'
    'ce:cerium|nd:neodymium|gd:gadolinium|hf:hafnium|ta:tantalum|w:tungsten|re:rhenium|os:osmium|'
    'ir:iridium|pt:platinum|au:gold|hg:mercury|tl:thallium|pb:lead|bi:bismuth|po:polonium|rn:radon|'
    'ra:radium|th:thorium|u:uranium|pu:plutonium|am:americium'
))

ELEMENT_SYMBOL_OF = {name: symbol for symbol, name in ELEMENT_NAMES.items()}
AMBIGUOUS_SYMBOLS = frozenset(_names('co|in|no|as|be|he|i|y|u|w|v|s|b|c|o|n|h|f|k|p'))

# Other names of one compound that the acronym rule cannot see, because the
# acronym is spelled out from another name ("PCE" from perchloroethylene).
FULL_NAME_SYNONYMS = {
    'perchloroethylene': 'tetrachloroethene', 'perchloroethene': 'tetrachloroethene',
    'tetrachloroethylene': 'tetrachloroethene',
}


# Three-letter amino-acid codes ("Val", "Met"): merged into the amino acid's
# name, which the entry is shown as, where the text mining gave both the same
# compound.
AMINO_ACID_CODES = {
    'ala': 'alanine', 'arg': 'arginine', 'asn': 'asparagine', 'asp': 'aspartic acid',
    'cys': 'cysteine', 'gln': 'glutamine', 'glu': 'glutamic acid', 'gly': 'glycine',
    'his': 'histidine', 'ile': 'isoleucine', 'leu': 'leucine', 'lys': 'lysine',
    'met': 'methionine', 'phe': 'phenylalanine', 'pro': 'proline', 'ser': 'serine',
    'thr': 'threonine', 'trp': 'tryptophan', 'tyr': 'tyrosine', 'val': 'valine',
}

# Numbered congeners written several ways: "PCB153", "PCB-153", "CB-153",
# "polychlorinated biphenyl-153" are one compound, as are "BDE47" and
# "BDE-47", or "PBB 153" and "polybrominated biphenyl 153".
_CONGENER_PATTERNS = [
    (re.compile(r'^(?:poly)?chlorinated biphenyl[\s-]*(\d{1,3})$'), 'pcb'),
    (re.compile(r'^p?cb[\s-]*(\d{1,3})$'), 'pcb'),
    (re.compile(r'^(?:poly)?brominated diphenyl ether[\s-]*(\d{1,3})$'), 'bde'),
    (re.compile(r'^p?bde[\s-]*(\d{1,3})$'), 'bde'),
    (re.compile(r'^(?:poly)?brominated biphenyl[\s-]*(\d{1,3})$'), 'pbb'),
    (re.compile(r'^pbb[\s-]*(\d{1,3})$'), 'pbb'),
]


def congener_id(name):
    """``"pcb-153"`` for any spelling of congener 153, else None (1 to 209 only)."""
    for pattern, family in _CONGENER_PATTERNS:
        match = pattern.match(name)
        if match and 1 <= int(match.group(1)) <= 209:
            return f'{family}-{int(match.group(1))}'
    return None


def acronym_pairs():
    """Acronym -> full name: the hand list, then the ones found in abstracts."""
    pairs = {short: full for short, full in FOUND_ACRONYMS.items() if short not in ACRONYM_BLOCKLIST}
    pairs.update({short: full for short, full in ACRONYMS.items() if short not in ACRONYM_BLOCKLIST})
    return pairs


# Short acronyms whose plural is the same thing ("PCB" / "PCBs").
SHORT_PLURALS = frozenset(_names(
    'pah|pcb|pbde|pcdd|pcdf|pbdd|pbdf|pfca|pfaa|pfsa|pfpa|pfpia|pfecas|ope|scfa|pufa|mufa|ufa|sfa|'
    'ftoh|hbcd|thm|hch|haa|pcn|cfc|hfc|fame|voc|nmhc|tmdc|vfa|plfa|ahl|itc|hbq|dntp|pha|tag|'
    'pac|pom|gsl|nhc|dag|lpc|bde|pbb|ocp|pop|bfr|nbfr|opfr|iron|urea|no2|tce|bpa|peg|mof|cnt|swcnt|mwcnt|'
    'enp|aoc|soa|vsc|pfas|pfaa'
))

# Singular words that name a class, so "X" and "Xs" are the same entry even
# though the singular was matched to one compound.
CLASS_WORDS = frozenset(_names(
    'sugar|flavonoid|flavonol|amine|alcohol|aldehyde|ester|ether|steroid|sterol|terpene|terpenoid|'
    'monoterpene|sesquiterpene|saponin|anthocyanin|tannin|estrogen|androgen|sulfide|peroxide|epoxide|'
    'microcystin|pyrethroid|fullerene|proanthocyanidin|glucosinolate|triglyceride|triacylglycerol|'
    'bile acid|carboxylic acid|schiff base|alkene|alkane|sulfonamide|perovskite|oxide|iron oxide|thiol|'
    'diol|phthalate|siloxane|polyphenol|carbohydrate|catechin|isoflavone|carotenoid|alkaloid|'
    'neonicotinoid|organophosphate|organochlorine|phospholipid|ceramide|glycoside|nitrosamine|'
    'phenolic acid|amino acid|fatty acid|hydroxide|halide|metal oxide|silicate|zeolite|mxene|'
    'bisphenol|paraben|surfactant|biocide|pesticide|herbicide|insecticide|fungicide|antibiotic'
))

# Stems of inorganic acids whose acid and anion stay separate entries.
_INORGANIC_STEMS = frozenset(_names(
    'nitr|nitros|carbon|phosphor|phosph|sulfur|sulf|chlor|perchlor|hypochlor|chlorous|brom|iod|'
    'arsen|selen|bor|silic|chrom|mangan|hydrochlor|hydrofluor|fluor|cyan|thiocyan|ars|molybd|tungst|vanad'
))

_SPELLING_FIXES = [
    (re.compile(r'sulph'), 'sulf'),
    (re.compile(r'aluminium'), 'aluminum'),
    (re.compile(r'caesium'), 'cesium'),
    (re.compile(r'^poly\(([^()]+)\)'), r'poly\1'),
    # Common misspellings in the text: "diochloroethene", "chlorethylene".
    (re.compile(r'diochloro'), 'dichloro'),
    (re.compile(r'chloreth'), 'chloroeth'),
]

# name -> (canonical name, canonical key or None); key -> canonical key.
_NAME_MAP = {}
_KEY_MAP = {}
# Any name of a chemical that has an acronym -> (full name, acronym), both
# lower case, so it is shown as "Full name (ACRONYM)".
_ACRONYM_DISPLAY = {}


def _compact(name):
    """Spelling-insensitive form: no spaces or hyphens, US spelling.

    A single letter keeps its separator, so "bisphenol s" (one compound)
    does not become "bisphenols" (the class) and "c-o" (a bond) does not
    become "co".
    """
    text = name
    for pattern, replacement in _SPELLING_FIXES:
        text = pattern.sub(replacement, text)
    tokens = [token for token in re.split(r'[\s\-]+', text) if token]
    if not tokens:
        return ''
    out = tokens[0]
    for previous, token in zip(tokens, tokens[1:]):
        single_letter = (len(token) == 1 and token.isalpha()) or (len(previous) == 1 and previous.isalpha())
        out += ('_' if single_letter else '') + token
    return out


def canonical_entry(name, key):
    """The merged ``(name, key)`` for one parsed chemical entry."""
    mapped = _NAME_MAP.get(name)
    if mapped is not None:
        name, key = mapped
    if key:
        key = _KEY_MAP.get(key, key)
    return name, key


def canonical_name(name):
    mapped = _NAME_MAP.get(name)
    return mapped[0] if mapped is not None else name


def canonical_key(key):
    return _KEY_MAP.get(key, key)


def acronym_display(name):
    """``(full name, acronym)`` if ``name`` is shown as "Full name (ACRONYM)"."""
    return _ACRONYM_DISPLAY.get(name)


def synonym_groups():
    """``{canonical name: [merged names]}`` for review."""
    groups = defaultdict(list)
    for name, (canon, _) in _NAME_MAP.items():
        groups[canon].append(name)
    return dict(groups)


class _UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, item):
        parent = self.parent.setdefault(item, item)
        if parent != item:
            parent = self.parent[item] = self.find(parent)
        return parent

    def union(self, a, b):
        root_a, root_b = self.find(a), self.find(b)
        if root_a != root_b:
            self.parent[root_b] = root_a


# Search terms of a class that name only part of it (nitro-PAHs, cyclic
# siloxanes) or something wider (fluorinated compounds): a search for them
# still shows the class, but they stay separate entries.
CLASS_TERMS_KEPT_APART = frozenset(_names(
    'nitro-pahs|oxy-pahs|alkylated pahs|cyclic siloxanes|cyclic volatile methylsiloxanes|'
    'volatile methylsiloxanes|cvms|vms|linear siloxanes|cyclosiloxanes|silicones|silicone|'
    'aroclor|aroclors|haa5|haa9|fluorinated compounds|synthetic pyrethroids|pfc|pfcs'
))


def _class_groups():
    groups = []
    for cls in CHEMICAL_CLASSES:
        canon = CLASS_CANONICAL.get(cls.key)
        if canon is None:
            continue
        terms = sorted(term for term in cls.terms if term not in CLASS_TERMS_KEPT_APART)
        names = [canon] + terms + GROUP_SYNONYMS.get(cls.key, [])
        groups.append(names)
    return groups


def _acid_stem(name):
    text = _compact(name)
    for suffix, stem_end in (('icacid', ''), ('ate', '')):
        if text.endswith(suffix):
            return text[:-len(suffix)] + stem_end
    return None


def build_synonyms(entry_counts):
    """Build the name and key maps from ``{(name, key): studies}``.

    Returns ``(name_map, key_map)``; ``learn_chemical_synonyms`` installs them.
    """
    mentions = Counter()
    keys_of = defaultdict(Counter)
    for (name, key), count in entry_counts.items():
        if not name:
            continue
        mentions[name] += count
        keys_of[name][key] += count

    def main_key(name):
        return keys_of[name].most_common(1)[0][0] if name in keys_of else None

    uf = _UnionFind()
    # Member that a class group hangs on -> the name the group is shown as.
    fixed_canonical = {}

    # 1. Classes and hand-made groups.
    for group in _class_groups() + NAMED_GROUPS:
        present = [name for name in group if name in mentions]
        if not present:
            continue
        for name in present[1:]:
            uf.union(present[0], name)
        fixed_canonical.setdefault(present[0], group[0])
    acronym_names = set()
    # Acronym (and its plural or singular) -> full name, for display.
    shown_pairs = {}

    def present(name):
        for variant in (name, name[:-1] if name.endswith('s') else name + 's'):
            if variant in mentions:
                return variant
        return None

    def same_compound(short, full):
        # A found acronym that the lookup matched to a different compound
        # than its full name ("LYS" was lysine, the full name lysozyme)
        # is left out. Hand-listed ones are trusted.
        if short in ACRONYMS or ACRONYM_DEFINITIONS.get(short, 0) >= TRUSTED_DEFINITIONS:
            return True
        key_short, key_full = main_key(short), main_key(full)
        if not key_short:
            return True
        return bool(key_full) and key_short[:14] == key_full[:14]

    pairs = acronym_pairs()
    if 'pce' not in ACRONYM_BLOCKLIST:
        pairs['pce'] = 'tetrachloroethene'
    for name, full in FULL_NAME_SYNONYMS.items():
        if name in mentions and full in mentions:
            uf.union(full, name)
    for symbol, element in ELEMENT_NAMES.items():
        key_symbol, key_element = main_key(symbol), main_key(element)
        if symbol in mentions and element in mentions and key_symbol and key_element in (key_symbol, None):
            uf.union(element, symbol)
            shown_pairs.setdefault(element, Counter())[symbol] += mentions[symbol] + 1
    for short, full in pairs.items():
        full_name = present(full)
        if not full_name:
            continue
        short_name = present(short) or short
        if short_name in mentions:
            if not same_compound(short_name, full_name):
                continue
            uf.union(full_name, short_name)
            acronym_names.update((short_name, full_name))
        shown_pairs.setdefault(full_name, Counter())[short_name] += mentions.get(short_name, 0) + 1

    # Other full names of the same compound join it: "perfluorooctanoate"
    # (the anion) and "trichloroethylene" have the InChIKey of
    # "perfluorooctanoic acid" and "trichloroethene" up to the protonation
    # letter. Stereoisomers (glucose, galactose) differ before that. The
    # names must also start alike, as the lookup gave some unrelated words
    # a compound's key ("shield" was zinc oxide).
    # Names of classes and groups are left alone: the lookup gave
    # "bisphenols" the key of bisphenol A.
    group_names = {name for group in _class_groups() + NAMED_GROUPS for name in group}
    by_key = defaultdict(list)
    for full_name in shown_pairs:
        key = main_key(full_name)
        if key and full_name not in group_names:
            by_key[key[:25]].append(full_name)

    def starts_alike(a, b):
        a, b = _compact(a), _compact(b)
        common = 0
        for x, y in zip(a, b):
            if x != y:
                break
            common += 1
        return common >= 8 or a.startswith(b) or b.startswith(a)

    for name in mentions:
        key = main_key(name)
        if not key or len(name) < 6 or name in shown_pairs or name in group_names:
            continue
        for full_name in by_key.get(key[:25], ()):
            same_ion = key == main_key(full_name) or (_acid_stem(name) and _acid_stem(name) == _acid_stem(full_name))
            if same_ion and starts_alike(name, full_name):
                uf.union(full_name, name)
                break

    # Amino-acid codes join the amino acid when both name one compound.
    for code, full in AMINO_ACID_CODES.items():
        if code in mentions and full in mentions:
            key_code, key_full = main_key(code), main_key(full)
            if not key_code or not key_full or key_code[:14] == key_full[:14]:
                uf.union(full, code)

    # 2. Spelling variants, and spellings of one numbered congener.
    by_compact = defaultdict(list)
    for name in mentions:
        by_compact[congener_id(name) or _compact(name)].append(name)
    for names in by_compact.values():
        for name in names[1:]:
            uf.union(names[0], name)

    # 3. Plurals.
    def plural_ok(singular, plural):
        if _compact(singular) in SHORT_PLURALS or singular in CLASS_WORDS:
            return True
        if len(_compact(singular)) < 5:
            return False
        key_s, key_p = main_key(singular), main_key(plural)
        if key_s == key_p or key_s is None:
            return True
        if key_p is None:
            # "carbon" / "carbons": a rare plural of one compound.
            return mentions[plural] <= 0.1 * mentions[singular]
        return False

    for compact, names in by_compact.items():
        if not compact.endswith('s'):
            continue
        singular_compact = compact[:-1]
        if singular_compact not in by_compact and re.search(r'(?:s|x|z|ch|sh)es$', compact):
            # "fluxes" -> "flux"; never "silicones" -> "silicon".
            singular_compact = compact[:-2]
        singular_names = by_compact.get(singular_compact)
        if not singular_names:
            continue
        singular = max(singular_names, key=mentions.__getitem__)
        plural = max(names, key=mentions.__getitem__)
        if plural_ok(singular, plural):
            uf.union(singular, plural)

    # Collect groups and pick each group's name and key.
    members = defaultdict(list)
    for name in mentions:
        members[uf.find(name)].append(name)
    name_map = {}
    for group in members.values():
        if len(group) < 2:
            continue
        canon = None
        is_class = False
        for name in group:
            fixed = fixed_canonical.get(name)
            if fixed:
                canon, is_class = fixed, True
                break
        if canon is None:
            canon = max(group, key=lambda name: (mentions[name], len(name), name))
            if canon in AMINO_ACID_CODES and AMINO_ACID_CODES[canon] in group:
                canon = AMINO_ACID_CODES[canon]
        if is_class:
            key = None
        elif any(name in acronym_names for name in group):
            # Take the key of the full names, not of an acronym that the
            # lookup matched to something else ("NO" was nobelium).
            full_keys = Counter()
            for name in group:
                if len(name) >= 6:
                    full_keys.update({k: c for k, c in keys_of[name].items() if k})
            # No full name has a key: then the acronym's key is a guess too
            # ("PLA" was matched to picolinic acid), so the group has none.
            key = full_keys.most_common(1)[0][0] if full_keys else None
        else:
            key = main_key(canon)
        for name in group:
            name_map[name] = (canon, key)

    class_names = {group[0] for group in _class_groups()}
    # Each group with an acronym is shown as "Full name (ACRONYM)": its most
    # used full name and the acronym defined for it most often. Classes use
    # CLASS_DISPLAY.
    display = {}
    groups_of = defaultdict(list)
    for name in mentions:
        groups_of[uf.find(name)].append(name)
    for root, group in groups_of.items():
        fixed = next((fixed_canonical[name] for name in group if name in fixed_canonical), None)
        if fixed in CLASS_DISPLAY:
            pair = CLASS_DISPLAY[fixed]
            for name in group:
                display[name] = pair
            display[fixed] = pair
            continue
        if fixed in class_names:
            # Other classes are shown by their own name ("Dioxins").
            continue
        element = next((name for name in group if name in ELEMENT_SYMBOL_OF), None)
        if element:
            for name in group:
                display[name] = (element, ELEMENT_SYMBOL_OF[element])
            continue
        # A symbol whose name never appears ("Au", no "gold"), unless the
        # symbol is also a common formula or word ("CO", "in").
        symbol = next((name for name in group if name in ELEMENT_NAMES
                       and name not in AMBIGUOUS_SYMBOLS and main_key(name)), None)
        if symbol:
            for name in group:
                display[name] = (ELEMENT_NAMES[symbol], symbol)
            # "gold" then finds the studies that wrote "Au".
            display.setdefault(ELEMENT_NAMES[symbol], (ELEMENT_NAMES[symbol], symbol))
            continue
        fulls = [name for name in group if name in shown_pairs]
        if not fulls:
            continue
        full = max(fulls, key=lambda name: (mentions[name], name))
        plural = full.endswith('s')
        shorts = shown_pairs[full]
        short = max(shorts, key=lambda name: (name.endswith('s') == plural, shorts[name], name))
        group_mentions = sum(mentions[name] for name in group)
        short_mentions = sum(mentions[name] for name in group if name in shorts or name in pairs)
        if short_mentions < MIN_ACRONYM_SHARE * group_mentions:
            continue
        for name in group:
            display[name] = (full, short)
        display.setdefault(short, (full, short))
    for name, (canon, _) in name_map.items():
        if name in display:
            display.setdefault(canon, display[name])

    # A name the lookup matched to one key in some studies and to none in
    # others is the same chemical: give it the key everywhere.
    for name, keys in keys_of.items():
        if name in name_map or None not in keys:
            continue
        found = [key for key in keys if key]
        if len(found) == 1:
            name_map[name] = (name, found[0])

    # 4. An organic acid and its anion share one key.
    key_mentions = Counter()
    key_stems = defaultdict(set)
    for (name, key), count in entry_counts.items():
        if not key:
            continue
        canon, canon_key = name_map.get(name, (name, key))
        key = canon_key or key
        key_mentions[key] += count
        stem = _acid_stem(name)
        if stem and len(stem) >= 4 and not any(stem.startswith(s) and len(stem) <= len(s) + 3
                                                for s in _INORGANIC_STEMS):
            key_stems[key].add(stem)
    by_skeleton = defaultdict(list)
    for key in key_mentions:
        by_skeleton[key[:25]].append(key)
    key_map = {}
    for keys in by_skeleton.values():
        if len(keys) < 2:
            continue
        keys.sort(key=lambda key: -key_mentions[key])
        for other in keys[1:]:
            for target in keys:
                if target == other or target in key_map:
                    continue
                if key_stems[target] & key_stems[other]:
                    key_map[other] = target
                    break
    # A name merged into a group by its key ("perfluorooctanoate" into PFOA)
    # brings its own protonation form of the key along.
    for name, (canon, key) in name_map.items():
        if not key:
            continue
        for other in keys_of.get(name, ()):
            if other and other != key and other[:25] == key[:25] and other not in key_map:
                key_map[other] = key
    # Point name-map keys at their merged key too.
    name_map = {
        name: (canon, key_map.get(key, key) if key else key)
        for name, (canon, key) in name_map.items()
    }
    # The shown form ("perfluorooctanoic acid (pfoa)") finds the chemical
    # too, as links and suggestions send it back.
    for name, (full, short) in list(display.items()):
        if name not in mentions:
            continue
        target = name_map.get(name) or (name, key_map.get(main_key(name), main_key(name)))
        for alias in (f'{full} ({short})', full, short):
            if alias not in mentions and alias not in name_map:
                name_map[alias] = target
    build_synonyms.last_display = display
    return name_map, key_map


def learn_chemical_synonyms(entry_counts):
    """Install the maps built from ``{(name, key): studies}`` (see ``build_synonyms``)."""
    name_map, key_map = build_synonyms(entry_counts)
    _NAME_MAP.clear()
    _NAME_MAP.update(name_map)
    _KEY_MAP.clear()
    _KEY_MAP.update(key_map)
    _ACRONYM_DISPLAY.clear()
    _ACRONYM_DISPLAY.update(build_synonyms.last_display)
    return name_map, key_map


def reset_chemical_synonyms():
    _NAME_MAP.clear()
    _KEY_MAP.clear()
    _ACRONYM_DISPLAY.clear()
