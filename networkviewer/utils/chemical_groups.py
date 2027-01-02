"""Sort chemicals into groups (organic, inorganic, PFAS, metals, ...).

The site used to decide "organic" by asking PubChem about each chemical while
a graph was being drawn, which was slow, failed without network access and
never reached the charts or lists. Groups are now decided here, offline, from
the chemical's name as the paper wrote it:

1. A hand list of names (``_EXACT_GROUPS``) and of classes recognised by words
   in the name (``_CLASS_RULES``), such as "perfluoro" for PFAS.
2. Names written as formulas (CO2, Fe(III), NH4+, HgCl2) are read element by
   element: carbon with hydrogen or a halogen is organic, and so on.
3. Names of elements and of inorganic ions and minerals ("nitrate",
   "goethite") are inorganic. Name endings typical of organic chemistry
   ("-ane", "-ol", "methyl") are organic.

A chemical can belong to several classes (PCBs are halogenated organics and
persistent organic pollutants). A name that none of the rules recognise is
in no group except "All", so filtering never guesses.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from .chemical_synonyms import acronym_display

ALL = 'All'
ORGANIC = 'Organic'
INORGANIC = 'Inorganic'
METALS = 'Metals and metalloids'
PFAS = 'PFAS'
HALOGENATED = 'Halogenated organics'
FLAME_RETARDANTS = 'Flame retardants and plasticizers'
HYDROCARBONS = 'Petroleum hydrocarbons and PAHs'
PESTICIDES = 'Pesticides'
PHARMACEUTICALS = 'Pharmaceuticals and hormones'
PLASTICS = 'Plastics and polymers'
AIR = 'Air pollutants and greenhouse gases'
NUTRIENTS = 'Nutrients (nitrogen and phosphorus)'
DBPS = 'Disinfection byproducts'

BROAD_GROUPS = [ORGANIC, INORGANIC]
CLASS_GROUPS = [
    METALS, PFAS, HALOGENATED, FLAME_RETARDANTS, HYDROCARBONS, PESTICIDES,
    PHARMACEUTICALS, PLASTICS, AIR, NUTRIENTS, DBPS,
]
GROUP_OPTIONS = [ALL] + BROAD_GROUPS + CLASS_GROUPS


def group_slug(group):
    """File-name-safe form of a group name ("Organic" -> "organic")."""
    return re.sub(r'[^a-z0-9]+', '_', str(group or ALL).lower()).strip('_') or 'all'


def resolve_group(value):
    """The group named by ``value`` (any case, or its slug); "All" if unknown."""
    text = str(value or '').strip()
    for group in GROUP_OPTIONS:
        if text.lower() == group.lower() or group_slug(text) == group_slug(group):
            return group
    return ALL


# --- Elements ---------------------------------------------------------------

_ELEMENTS = {
    'H': 'hydrogen', 'He': 'helium', 'Li': 'lithium', 'Be': 'beryllium', 'B': 'boron',
    'C': 'carbon', 'N': 'nitrogen', 'O': 'oxygen', 'F': 'fluorine', 'Ne': 'neon',
    'Na': 'sodium', 'Mg': 'magnesium', 'Al': 'aluminum', 'Si': 'silicon', 'P': 'phosphorus',
    'S': 'sulfur', 'Cl': 'chlorine', 'Ar': 'argon', 'K': 'potassium', 'Ca': 'calcium',
    'Sc': 'scandium', 'Ti': 'titanium', 'V': 'vanadium', 'Cr': 'chromium', 'Mn': 'manganese',
    'Fe': 'iron', 'Co': 'cobalt', 'Ni': 'nickel', 'Cu': 'copper', 'Zn': 'zinc',
    'Ga': 'gallium', 'Ge': 'germanium', 'As': 'arsenic', 'Se': 'selenium', 'Br': 'bromine',
    'Kr': 'krypton', 'Rb': 'rubidium', 'Sr': 'strontium', 'Y': 'yttrium', 'Zr': 'zirconium',
    'Nb': 'niobium', 'Mo': 'molybdenum', 'Tc': 'technetium', 'Ru': 'ruthenium', 'Rh': 'rhodium',
    'Pd': 'palladium', 'Ag': 'silver', 'Cd': 'cadmium', 'In': 'indium', 'Sn': 'tin',
    'Sb': 'antimony', 'Te': 'tellurium', 'I': 'iodine', 'Xe': 'xenon', 'Cs': 'cesium',
    'Ba': 'barium', 'La': 'lanthanum', 'Ce': 'cerium', 'Pr': 'praseodymium', 'Nd': 'neodymium',
    'Pm': 'promethium', 'Sm': 'samarium', 'Eu': 'europium', 'Gd': 'gadolinium', 'Tb': 'terbium',
    'Dy': 'dysprosium', 'Ho': 'holmium', 'Er': 'erbium', 'Tm': 'thulium', 'Yb': 'ytterbium',
    'Lu': 'lutetium', 'Hf': 'hafnium', 'Ta': 'tantalum', 'W': 'tungsten', 'Re': 'rhenium',
    'Os': 'osmium', 'Ir': 'iridium', 'Pt': 'platinum', 'Au': 'gold', 'Hg': 'mercury',
    'Tl': 'thallium', 'Pb': 'lead', 'Bi': 'bismuth', 'Po': 'polonium', 'At': 'astatine',
    'Rn': 'radon', 'Fr': 'francium', 'Ra': 'radium', 'Ac': 'actinium', 'Th': 'thorium',
    'Pa': 'protactinium', 'U': 'uranium', 'Np': 'neptunium', 'Pu': 'plutonium', 'Am': 'americium',
    'Cm': 'curium', 'D': 'deuterium',
}
_NONMETALS = {'H', 'He', 'C', 'N', 'O', 'F', 'Ne', 'P', 'S', 'Cl', 'Ar', 'Br', 'Kr', 'I',
              'Xe', 'Rn', 'D', 'B', 'Si'}
_HALOGENS = {'F', 'Cl', 'Br', 'I'}
# Sodium, potassium, calcium and magnesium are major ions, not the trace
# metals people mean by "metals" in environmental chemistry.
_MAJOR_IONS = {'Na', 'K', 'Ca', 'Mg'}
_METAL_SYMBOLS = set(_ELEMENTS) - _NONMETALS - _MAJOR_IONS
_ELEMENT_NAMES = {name: symbol for symbol, name in _ELEMENTS.items()}
_ELEMENT_NAMES.update({'aluminium': 'Al', 'sulphur': 'S', 'caesium': 'Cs'})
_METAL_WORDS = {name for name, symbol in _ELEMENT_NAMES.items() if symbol in _METAL_SYMBOLS}
# Iron, manganese and uranium minerals.
_METAL_WORDS |= {
    'goethite', 'hematite', 'magnetite', 'maghemite', 'ferrihydrite', 'lepidocrocite',
    'schwertmannite', 'jarosite', 'siderite', 'pyrite', 'mackinawite', 'greigite',
    'birnessite', 'vernadite', 'uraninite', 'green rust',
}
_METAL_WORDS |= {'ferrous', 'ferric', 'cupric', 'cuprous', 'mercuric', 'mercurous',
                 'stannous', 'plumbous', 'uranyl', 'chromate', 'dichromate', 'arsenate',
                 'arsenite', 'selenate', 'selenite', 'permanganate', 'metal', 'metals',
                 'metalloid', 'metalloids', 'heavy metal', 'heavy metals', 'titania',
                 'alumina', 'organotin', 'organotins', 'organomercury', 'methylmercury',
                 'monomethylmercury', 'dimethylmercury', 'meHg'.lower(), 'mmhg', 'tributyltin',
                 'tbt', 'zvi', 'nzvi', 'roxarsone', 'cisplatin'}
# Selenium and arsenic are counted with metals, as environmental chemistry does.
_METAL_WORDS |= {'arsenic', 'selenium', 'antimony'}
_METAL_SYMBOLS |= {'As', 'Se', 'Sb'}

# --- Names that are not chemicals -------------------------------------------

# Words the text-mining step took for chemicals: agencies, places, methods.
NON_CHEMICAL_NAMES = frozenset({
    'epa', 'usepa', 'us epa', 'u.s. epa', 'eu', 'fda', 'iso', 'sea', 'riverine',
    'lacustrine', 'estuarine', 'marine',
    'lc', 'uv', 'lewis acid', 'brønsted acid', 'bronsted acid', 'exhaust gas',
})


# Companies named in methods sections ("Monsanto Co., St. Louis").
NON_CHEMICAL_NAMES |= frozenset({'monsanto co', 'monsanto'})

# Methods, equipment and NMR nuclei read as chemicals: "BET" surface area,
# "LCA" life cycle assessment, "cyclone" separators, "aldol" reactions,
# "31P" and "1H" NMR, "dispatch" of power plants.
NON_CHEMICAL_NAMES |= frozenset({
    'bet', 'lca', 'cyclone', 'aldol', 'dispatch', '(1)h', '31p', '1h', '13c nmr', 'singular',
})

# Organisms, cited authors, isotope ratios, chemical bonds and numbers with
# units, found in main.csv by scripts/find_non_chemicals.py ("Bifidobacterium",
# "Schwartz JD", "δ13C", "C-Cl", "cis-DCE · m(-2)").
def _load_found_non_chemicals():
    path = Path(__file__).resolve().parents[2] / 'data' / 'non_chemical_names.json'
    try:
        return frozenset(json.loads(path.read_text()))
    except (OSError, ValueError):
        return frozenset()


NON_CHEMICAL_NAMES |= _load_found_non_chemicals()

# Genetically modified crop events ("MON 87427", "NK603", "DAS-40278-9"):
# names of plant lines, not of chemicals.
_GM_EVENT = re.compile(r'^(?:mon|das|syn|dp|nk)[\s-]?\d{3,}(?:-\d)?\b')


# Substituents: parts of a molecule, not chemicals ("methyl", "4-hydroxybenzyl").
# Radicals that are reactive species in their own right (hydroxyl, peroxyl,
# phenoxyl), ions (uranyl, vanadyl), classes (carbonyls) and pesticides whose
# names end in -yl (carbaryl, metalaxyl) are not listed and stay.
SUBSTITUENT_NAMES = frozenset({
    'methyl', 'ethyl', 'propyl', 'isopropyl', 'butyl', 'hexyl', 'octyl', 'dodecyl', 'octadecyl',
    'phenyl', '4-phenyl', 'benzyl', 'hydroxybenzyl', '4-hydroxybenzyl', '2-hydroxybenzyl',
    'acyl', 'aryl', 'alkyl', 'dialkyl', 'diaryl', 'acetyl', 'formyl', 'carboxyl', 'carboxyls',
    'hydroxyls', 'carboxymethyl', 'hydroxymethyl', 'hydroxyethyl', 'hydroxypropyl', 'aminopropyl',
    'sulfhydryl', 'sulfonyl', 'phosphoryl', 'silyl', 'trimethylsilyl', 'trityl', 'methoxyl',
    'trifluoromethyl', 'pentafluorophenyl', 'allyl', 'propargyl', 'cyclohexyl', 'naphthyl',
    '1-naphthyl', 'pyridyl', 'pyridinyl', 'piperazinyl', 'ferrocenyl', 'diethylaminoethyl',
    'alkenyl', 'alkynyl', 'ethynyl', 'dimethyl', 'diethyl', 'monomethyl', 'glycosyl', 'glucosyl',
    'galactosyl', 'aminoacyl', 'glutamyl', 'γ-glutamyl', 'prolyl', 'lysyl', 'tyrosyl',
    'cysteinyl', 'galloyl', 'feruloyl', 'palmitoyl', 'malonyl', 'methacryloyl', 'guaiacyl',
    'syringyl', 'xyl', 'cooh', 'nh2', 'ch2', 'ch3', 'methoxy', 'methylene',
})


def is_non_chemical(name):
    text = re.sub(r'\s+', ' ', str(name or '').strip()).lower()
    # A single letter or symbol ("N", "H", "π") is a piece of a formula or
    # of a longer name ("N-terminal"), never what a study is about.
    if len(text) == 1:
        return True
    return text in NON_CHEMICAL_NAMES or text in SUBSTITUENT_NAMES or bool(_GM_EVENT.match(text))


# --- Hand list --------------------------------------------------------------

def _names(text):
    return {item.strip() for item in text.split('|') if item.strip()}


_INORGANIC_NAMES = _names("""
water|ozone|hydrogen peroxide|superoxide|hydroxyl|hydroxyl radical|hydroxide|hydroxides|
peroxide|singlet oxygen|nitrate|nitrates|nitrite|nitrites|ammonium|ammonia|ammonium sulfate|
ammonium nitrate|sulfate|sulfates|sulphate|sulfite|sulfide|sulfides|thiosulfate|bisulfide|
phosphate|phosphates|orthophosphate|polyphosphate|pyrophosphate|phosphite|chloride|bromide|
iodide|fluoride|carbonate|carbonates|bicarbonate|hydrogen carbonate|carbonic acid|cyanide|
perchlorate|chlorate|chlorite|bromate|iodate|hypochlorite|hypochlorous acid|hypobromous acid|
chlorine dioxide|chloramine|chloramines|monochloramine|dichloramine|persulfate|peroxydisulfate|
peroxymonosulfate|permanganate|ferrate|chromate|dichromate|arsenate|arsenite|selenate|selenite|
silicate|silicates|silica|silica gel|silicon dioxide|nitric acid|nitrous acid|sulfuric acid|
hydrochloric acid|hydrofluoric acid|phosphoric acid|nitric oxide|nitrous oxide|nitrogen oxide|
nitrogen oxides|nitrogen dioxide|dinitrogen pentoxide|sulfur dioxide|sulfur trioxide|
carbon monoxide|carbon dioxide|hydrogen sulfide|sulfur hexafluoride|oxide|oxides|metal oxide|
metal oxides|iron oxide|iron oxides|iron oxyhydroxide|iron oxyhydroxides|manganese oxide|
manganese oxides|zinc oxide|copper oxide|titanium dioxide|cerium oxide|graphite|diamond|
graphene|graphene oxide|carbon black|black carbon|soot|fullerene|fullerenes|carbon nanotubes|
carbon nanotube|biochar|activated carbon|charcoal|clay|clays|zeolite|zeolites|alumina|titania|
uranyl|radionuclide|radionuclides|halogen|halogens|metal|metals|heavy metals|transition metal|
transition metals|salt|salts|sodium chloride|potassium chloride|calcium carbonate|
calcium chloride|gypsum|quartz|calcite|aragonite|dolomite|limestone|apatite|hydroxyapatite|
struvite|kaolinite|montmorillonite|smectite|bentonite|illite|birnessite|vernadite|goethite|
hematite|magnetite|maghemite|ferrihydrite|lepidocrocite|schwertmannite|jarosite|siderite|
pyrite|mackinawite|greigite|green rust|uraninite|hydrous ferric oxide|zero-valent iron|
zerovalent iron|nzvi|zvi|ferrous iron|ferric iron|ferrous|ferric|hexavalent chromium|
trivalent chromium|elemental mercury|inorganic mercury|nitrogen|oxygen|hydrogen|carbon|
deuterium|tritium|electron|electrons|proton|protons|ions|ion|nox|noy|sox|reactive nitrogen
""")

_ORGANIC_NAMES = _names("""
methylmercury|monomethylmercury|dimethylmercury|mehg|mmhg|tributyltin|tbt|organotin|
organotins|roxarsone|dimethylarsinic acid|monomethylarsonic acid|cacodylic acid|
acetate|formate|oxalate|citrate|lactate|propionate|butyrate|pyruvate|succinate|malonate|
benzoate|sorbate|tnt|trinitrotoluene|rdx|hmx|glutathione|gsh|edta|nta|urea|creatinine|atp|glucose|sucrose|fructose|
cellulose|lignin|chitin|starch|sugar|sugars|carbohydrate|carbohydrates|amino acid|amino acids|
protein|proteins|peptide|peptides|lipid|lipids|fatty acid|fatty acids|humic acid|humic acids|
fulvic acid|fulvic acids|humic substances|chlorophyll|chlorophyll a|levoglucosan|
microcystin|microcystins|microcystin-lr|mc-lr|vitellogenin|cholesterol|caffeine|
natural organic matter|dissolved organic matter|dissolved organic carbon|organic matter|
organic carbon|doc|dom|nom|toc|poc|pom|soa|organic aerosol|secondary organic aerosol|
hydrocarbon|hydrocarbons|aromatic hydrocarbons|petroleum|crude oil|oil|gasoline|diesel|
kerosene|coal tar|creosote|asphalt|bitumen|coal|lignite|kerogen|quinone|quinones|semiquinone|
alcohol|alcohols|aldehyde|aldehydes|ketone|ketones|ester|esters|ether|ethers|amine|amines|
amide|amides|thiol|thiols|carboxylic acid|carboxylic acids|carboxylate|phenolic|phenolics|
phenols|vocs|voc|volatile organic compounds|organosulfates|organosulfate|organohalide|
organohalides|organochlorine|organochlorines|organophosphate|organophosphates|organophosphorus|
organofluorine|methyl|ethyl|carboxyl|carbonyl|carbonyls|nitro|azo|steroid|steroids|
""")

_EXACT_GROUPS = {name: {INORGANIC} for name in _INORGANIC_NAMES}
for _name in _ORGANIC_NAMES:
    _EXACT_GROUPS[_name] = {ORGANIC}


# --- Classes recognised by words in the name --------------------------------
# Each rule: (group, implied broad group or None, compiled pattern). Patterns
# run on the lower-case name; short acronyms are matched as whole words.

def _words(text):
    items = sorted(_names(text), key=len, reverse=True)
    return r'(?<![a-z0-9])(?:' + '|'.join(re.escape(item) for item in items) + r')(?![a-z0-9])'


# BDE-47, BDE209, penta-BDE: single brominated diphenyl ether congeners.
_BDE = r'(?<![a-z])(?:[a-z]+-)?bdes?(?:-?\d+)?(?![a-z])|'
_PFAS = (
    r'perfluoro|polyfluoro|fluorotelomer|(?<![a-z])pf[a-z]{1,4}s?(?![a-z])|'
    r'(?<![a-z])(?:fto?hs?|ftsa|ftca|genx|hfpo-da|adona|f-53b|ptfe|teflon|pvdf|pfas|'
    r'polytetrafluoroethylene|organofluorines?)(?![a-z])'
)
_HALOGENATED = (
    r'chlor(?!ophyll|ide|ate|ite|ine(?! dioxide)|amine|ination)|brom(?!ide|ate|ine)|iod(?!ide|ate|ine)|'
    + _BDE + r'fluoro|halo(?!gens?\b)|dioxin|dibenzofuran|' + _words(
        'pcb|pcbs|aroclor|aroclors|ocdd|ocdf|pbdds|pbdfs|hbcds|pcdd|pcdds|pcdf|pcdfs|pcdd/fs|pbdd|pbdf|tcdd|pcn|pcns|pbde|pbdes|hbcd|hbcdd|'
        'tbbpa|ddt|ddts|dde|ddd|hch|hchs|lindane|chlordane|chlordanes|dieldrin|aldrin|endrin|'
        'heptachlor|endosulfan|mirex|toxaphene|hcb|tce|pce|cps|sccps|mccps|dechlorane plus|'
        'dbdpe|triclosan|triclocarban|tcs|tcc|pcp|thms|haas|vinyl chloride|pvc|halocarbons|'
        'cfcs|hfcs|organohalide|organohalides|organochlorine|organochlorines'))
_FLAME_RETARDANTS = (
    _BDE + r'phthalate|bisphenol|brominated|flame retardant|plasticizer|paraffin|' + _words(
        'pbde|pbdes|hbcd|hbcdd|tbbpa|ope|opes|opfr|opfrs|organophosphate ester|'
        'organophosphate esters|tphp|tpp|triphenyl phosphate|tcep|tcpp|tdcpp|tdcipp|tbep|'
        'dechlorane plus|dp|dbdpe|decabromodiphenyl ethane|cps|sccps|mccps|deca-bde|'
        'bpa|bps|bpf|bpaf|dehp|dbp|dinp|didp|dep|dmp|bbp|mehp|dehtp|dinch|'
        'nonylphenol|4-nonylphenol|octylphenol|alkylphenol|alkylphenols'))
_HYDROCARBONS = (
    r'polycyclic aromatic|polyaromatic|naphth|anthracen|phenanthren|pyrene|fluoranthen|'
    r'chrysen|benzo\[|benz\[|benzo\(|fluoren|acenaphth|petroleum|crude oil|gasoline|diesel|'
    r'kerosene|coal tar|creosote|bitumen|asphalt|hydrocarbon|naphthenic|alkane|' + _words(
        'pah|pahs|oil|oils|bap|btex|benzene|toluene|ethylbenzene|xylene|xylenes|o-xylene|'
        'm-xylene|p-xylene|mtbe|nas|n-alkanes|hopane|hopanes|sterane|steranes|phe'))
_PESTICIDES = (
    r'pesticid|herbicid|insecticid|fungicid|neonicotinoid|pyrethr|organophosphorus pesticide|'
    r'conazole|strobin|' + _words(
        'atrazine|desethylatrazine|simazine|propazine|terbuthylazine|chlorpyrifos|diazinon|'
        'malathion|parathion|methyl parathion|fenitrothion|dimethoate|azinphos-methyl|'
        'glyphosate|ampa|glufosinate|imidacloprid|clothianidin|thiamethoxam|acetamiprid|'
        'thiacloprid|dinotefuran|nitenpyram|fipronil|permethrin|cypermethrin|bifenthrin|'
        'cyfluthrin|deltamethrin|lambda-cyhalothrin|cyhalothrin|esfenvalerate|fenvalerate|'
        'carbaryl|carbofuran|aldicarb|methomyl|2,4-d|mcpa|mecoprop|dicamba|triclopyr|'
        'clopyralid|picloram|metolachlor|s-metolachlor|alachlor|acetochlor|diuron|linuron|'
        'isoproturon|chlorotoluron|trifluralin|pendimethalin|paraquat|diquat|bentazone|'
        'metribuzin|metsulfuron|chlorsulfuron|mancozeb|chlorothalonil|captan|folpet|'
        'boscalid|fluopyram|carbendazim|thiabendazole|ddt|ddts|dde|ddd|p,p\'-ddt|p,p\'-dde|'
        'dichlorodiphenyltrichloroethane|hch|hchs|alpha-hch|α-hch|gamma-hch|β-hch|lindane|'
        'hexachlorocyclohexane|hexachlorocyclohexanes|chlordane|chlordanes|dieldrin|aldrin|'
        'endrin|heptachlor|endosulfan|mirex|toxaphene|methoxychlor|chlordecone|kepone|'
        'hcb|hexachlorobenzene|pentachlorophenol|pcp|tributyltin|tbt|deet|spinosad|'
        'abamectin|ivermectin|chlorantraniliprole|sulfoxaflor|flupyradifurone'))
_PHARMACEUTICALS = (
    r'pharmaceutic|antibiotic|antidepress|estrogen|oestrogen|estradiol|estrone|estriol|'
    r'androgen|testosterone|progest|steroid|glucocortic|thyroid hormone|thyrox|'
    r'triiodothyronine|cycline|floxacin|mycin|sulfonamide|sulfameth|sulfadiaz|' + _words(
        'ee2|e1|e2|e3|t3|t4|carbamazepine|cbz|sulfamethoxazole|smx|trimethoprim|diclofenac|'
        'ibuprofen|naproxen|ketoprofen|acetaminophen|paracetamol|fluoxetine|sertraline|'
        'citalopram|venlafaxine|metformin|atenolol|metoprolol|propranolol|gemfibrozil|'
        'bezafibrate|clofibric acid|caffeine|cotinine|nicotine|amoxicillin|penicillin|'
        'tetracycline|oxytetracycline|chlortetracycline|lincomycin|tylosin|monensin|'
        'cocaine|benzoylecgonine|methamphetamine|amphetamine|morphine|codeine|oxycodone|'
        'fentanyl|thc|cannabinoid|cannabinoids|tramadol|lidocaine|iopromide|metoprolol|'
        'gabapentin|lamotrigine|oxazepam|diazepam|cortisol|dexamethasone|17α-ethinylestradiol|'
        'ethinylestradiol|drug|drugs|ppcps|ppcp|hormone|hormones|vitellogenin'))
_PLASTICS = (
    r'plastic|polyethylene|polypropylene|polystyrene|polyvinyl|polyamide|nylon|polyurethane|'
    r'polyester|polycarbonate|polymethyl methacrylate|polylactic|polyacrylamide|'
    r'polydimethylsiloxane|polyvinylpyrrolidone|siloxane|tire wear|tyre wear|rubber|'
    r'polymer|' + _words(
        'pvc|pet|pmma|pla|phb|pdms|ldpe|hdpe|density polyethylene|'
        'ptfe|teflon|pvdf|pvp|pva'))
_AIR = (
    r'particulate matter|nitrogen oxide|nitrogen dioxide|nitric oxide|nitrous oxide|'
    r'sulfur dioxide|carbon dioxide|carbon monoxide|methane|ozone|black carbon|soot|'
    r'greenhouse|volatile organic|organic aerosol|isoprene|terpene|pinene|limonene|'
    r'levoglucosan|glyoxal|formaldehyde|acetaldehyde|chlorofluorocarbon|halocarbon|' + _words(
        'co2|co|ch4|n2o|no|no2|nox|noy|o3|so2|sox|so3|nh3|hono|n2o5|hcho|pm|pm2.5|pm10|pm1|'
        'voc|vocs|svoc|svocs|soa|bc|ec|cfcs|cfc|hfcs|hfc|hcfcs|sf6|ammonia|hno3|pan|oh'))
_NUTRIENTS = (
    r'nitrate|nitrite|ammoni|phosphat|struvite|^(?:nitrogen|phosphorus|n|p)$|' + _words(
        'no3|no3-|no2-|nh4|nh4+|nh3|po4|po43-|urea|din|dip|tn|tp|srp|'
        'reactive nitrogen|total nitrogen|total phosphorus'))
_DBPS = (
    r'disinfection by-?product|trihalomethane|haloacetic|haloacetonitrile|haloacetamide|'
    r'halonitromethane|nitrosamine|nitrosodimethylamine|iodinated|chloroform|'
    r'bromoform|bromodichloromethane|dibromochloromethane|bromate|chlorite|chlorate|' + _words(
        'thm|thms|haa|haas|han|hans|ndma|nnitrosodimethylamine|dbp|dbps|tcm|tbm|bdcm|dbcm|'
        'mx|chloral hydrate|cyanogen chloride'))

_CLASS_RULES = [
    (PFAS, ORGANIC, re.compile(_PFAS)),
    (HALOGENATED, ORGANIC, re.compile(_HALOGENATED)),
    (FLAME_RETARDANTS, ORGANIC, re.compile(_FLAME_RETARDANTS)),
    (HYDROCARBONS, ORGANIC, re.compile(_HYDROCARBONS)),
    (PESTICIDES, ORGANIC, re.compile(_PESTICIDES)),
    (PHARMACEUTICALS, ORGANIC, re.compile(_PHARMACEUTICALS)),
    (PLASTICS, ORGANIC, re.compile(_PLASTICS)),
    (AIR, None, re.compile(_AIR)),
    (NUTRIENTS, None, re.compile(_NUTRIENTS)),
    (DBPS, None, re.compile(_DBPS)),
]
# Only these classes may be read from a single-letter or two-letter name.
_SHORT_NAME_CLASSES = {AIR, NUTRIENTS, METALS}

# --- Formulas ---------------------------------------------------------------

# Formulas written without digits or lower-case letters that are still formulas.
_PLAIN_FORMULAS = {'HONO', 'HCHO', 'COOH', 'HCOOH', 'KOH', 'HCN', 'OCS', 'COS', 'HNO', 'HOO'}
_INORGANIC_CARBON = {'CO', 'CO2', 'CO3', 'HCO3', 'H2CO3', 'CN', 'HCN', 'SCN', 'OCN', 'CS2', 'COS'}
_ELEMENT_RE = '|'.join(sorted(_ELEMENTS, key=len, reverse=True))
_FORMULA_TOKEN = re.compile(rf'({_ELEMENT_RE})(\d*)')
_SUBSCRIPTS = str.maketrans('₀₁₂₃₄₅₆₇₈₉⁺⁻', '0123456789+-')
_FORMULA_CHARS = re.compile(r'^[A-Za-z0-9()\[\]+\-•·*.]+$')


def _formula_elements(name):
    """Element symbols of ``name`` when it is written as a formula, else None.

    Isotope labels ("13C", "(15)N"), charges ("NH4+", "SO4(2-)"), oxidation
    states ("Fe(III)") and radical dots ("•OH") are ignored. All-capital words
    of three or more letters with no digit (PCB, PVC) are read as acronyms, not
    formulas.
    """
    text = name.strip().translate(_SUBSCRIPTS)
    text = re.sub(r'^(?:[α-ω]|alpha|beta|gamma|delta|[a-z])-(?=[A-Z])', '', text)  # α-Fe2O3
    if not text or not _FORMULA_CHARS.match(text):
        return None
    text = re.sub(r'^[•·*]+|[•·*]+$', '', text)
    text = re.sub(r'^\(?\d+\)?(?=[A-Z])', '', text)  # isotope mass number
    text = re.sub(r'\((?:[IV]+|0|\d?[+-]|[+-]\d?)\)', '', text)  # Fe(III), SO4(2-)
    text = re.sub(r'\((\d+)\)', r'\1', text)  # CO(2) -> CO2
    text = re.sub(r'(\d*[+-]+\d*|[+-])$', '', text)  # trailing charge
    text = text.replace('(', '').replace(')', '').replace('[', '').replace(']', '')
    if not text or not text[0].isupper():
        return None
    tokens = _FORMULA_TOKEN.findall(text)
    if ''.join(symbol + count for symbol, count in tokens) != text:
        return None
    has_digit = any(char.isdigit() for char in text)
    has_lower = any(char.islower() for char in text)
    if not has_digit and not has_lower and len(text) > 2 and text not in _PLAIN_FORMULAS:
        return None
    symbols = [symbol for symbol, _ in tokens]
    if len(symbols) == 1 and len(text) == 1 and text in {'D', 'E'}:
        return None
    return symbols, text


def _formula_groups(name):
    parsed = _formula_elements(name)
    if parsed is None:
        return None
    symbols, text = parsed
    elements = set(symbols)
    groups = set()
    if 'C' in elements and text not in _INORGANIC_CARBON and (
        'H' in elements or elements & _HALOGENS or len(elements) == 1 and symbols.count('C') > 1
    ):
        if elements == {'C'}:
            groups.add(INORGANIC)  # C60 and other bare carbon
        else:
            groups.add(ORGANIC)
            if elements & _HALOGENS:
                groups.add(HALOGENATED)
    else:
        groups.add(INORGANIC)
    if elements & _METAL_SYMBOLS:
        groups.add(METALS)
    return groups


# --- Name endings -----------------------------------------------------------

_ORGANIC_MARKERS = re.compile(
    r'(?:ane|anes|ene|enes|yne|ol|ols|diol|triol|one|ones|anone|al(?<=anal)|aldehyde|'
    r'oic acid|ic acid(?<=[a-z]{4}oic acid)|oate|oates|amide|amides|amine|amines|nitrile|'
    r'nitriles|thiol|thiols|ether|ethers|ester|esters|imine|ose|oses|ide(?<=glycoside)|'
    r'phenone|ylate|anoate|enoate|azole|azoles|azine|azines|idine|idines|oxin|oxins|'
    r'furan|furans|phenol|phenols|quinone|quinones|benzene|toluene|xylene|styrene|'
    r'cycline|mycin|floxacin|ine|ines|ein|ic acid|ic acids)$'
    r'|methyl|ethyl|propyl|butyl|pentyl|hexyl|heptyl|octyl|nonyl|decyl|phenyl|benzyl|'
    r'vinyl|acetyl|benz|phen|naphth|tolu|pyr|indol|quinol|furan|thiophen|cyclo|'
    r'carboxy|hydroxy(?!l\b|ide)|methoxy|ethoxy|acet|formic|oxalic|citric|lactic|'
    r'glucos|glycol|glycer|glyox|sacchar|organo|alkyl|aryl|alkene|alkane|terpen|steroid'
)
_INORGANIC_MARKERS = re.compile(
    r'(?:ate|ates|ite|ites|ide|ides)$|^(?:sodium|potassium|calcium|magnesium|ammonium|'
    r'lithium|barium|strontium|cesium|hydrogen|nitrogen|sulfur|phosphorus)\b'
)


def _word_metal(lower):
    if lower in _METAL_WORDS:
        return True
    words = re.findall(r"[a-z]+", lower)
    return any(word in _METAL_WORDS for word in words)


@lru_cache(maxsize=None)
def chemical_groups(name):
    """Frozen set of groups for one chemical name (any case)."""
    raw = re.sub(r'\s+', ' ', str(name or '')).strip()
    if not raw or is_non_chemical(raw):
        return frozenset()
    # "Perfluorooctanoic acid (PFOA)": a chemical shown with its acronym is
    # in the groups of either name.
    shown = re.match(r'^(.*\S)\s+\(([^()]+)\)$', raw)
    if shown and acronym_display(shown.group(1).lower()):
        return chemical_groups(shown.group(1)) | chemical_groups(shown.group(2))
    # "nitrite (NO2-)": classify the name, not the note in brackets.
    raw = re.sub(r'\s+\([^()]*\)$', '', raw) or raw
    lower = raw.lower()
    groups = set()

    exact = _EXACT_GROUPS.get(lower)
    short = len(lower) <= 2
    # "Co" is cobalt, "CO" carbon monoxide: two-letter element symbols with a
    # lower-case letter are only ever elements.
    element_symbol = short and raw in _ELEMENTS and any(c.islower() for c in raw)
    class_broad = set()
    for group, broad, pattern in _CLASS_RULES:
        if short and group not in _SHORT_NAME_CLASSES:
            continue
        if element_symbol and group != METALS:
            continue
        if pattern.search(lower):
            groups.add(group)
            if broad:
                class_broad.add(broad)
    # An acronym that names an organic class (PFCAs) is not a formula (P-F-C-As).
    formula = None if exact or class_broad else _formula_groups(raw)
    if not exact and formula is None:
        groups |= class_broad

    if exact:
        groups |= exact
    elif formula is not None:
        groups |= formula
    elif not groups & {ORGANIC, INORGANIC}:
        symbol = _ELEMENT_NAMES.get(lower)
        if symbol:
            groups.add(INORGANIC)
        elif _ORGANIC_MARKERS.search(lower):
            groups.add(ORGANIC)
        elif _INORGANIC_MARKERS.search(lower) or _word_metal(lower):
            groups.add(INORGANIC)

    if formula is None and _word_metal(lower):
        groups.add(METALS)
    if ORGANIC in groups and INORGANIC in groups:
        # Organic class words win over inorganic endings ("vinyl chloride").
        groups.discard(INORGANIC)
    if INORGANIC in groups:
        # Classes of organic chemicals never hold an inorganic one
        # ("chlorine dioxide" is not a halogenated organic).
        groups -= {group for group, broad, _ in _CLASS_RULES if broad == ORGANIC}
    return frozenset(groups)


def in_group(name, group):
    """True when ``name`` belongs to ``group`` ("All" matches every chemical)."""
    group = resolve_group(group)
    if group == ALL:
        return not is_non_chemical(name)
    return group in chemical_groups(name)
