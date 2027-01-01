"""Find authors whose listed affiliation is a company or an industry-backed body.

A study can have industry ties without naming industry as a funder: one or
more of its authors works for a company (Dow, ExxonMobil, a consultancy) or
for an industry-backed organisation (the American Chemistry Council, EPRI,
the Health Effects Institute). This module reads each study's
``Affiliations`` text and reports those organisations, so the site can show
industry co-authorship next to industry funding.

The two types are the funder types used elsewhere: ``Company`` (shown as
"Corporate") and ``Industry Nonprofit`` (shown as "Industry-backed").

How an affiliation is read
--------------------------

Each author's affiliation entry (separated by ``" | "``) is cut into
organisation units at ``";"`` and at ``", and "``, so "Department of
Chemistry, University X, and Shell Global Solutions, Amsterdam" gives two
units. A unit is industry when:

1. it names a known company or industry-backed body (``KNOWN_ORGANISATIONS``,
   checked in order, first match wins), or
2. one of its comma-separated parts carries a company legal form ("Inc.",
   "Ltd.", "LLC", "GmbH", "Corporation", "Co., Ltd.", "S.A.", "B.V.", ...).

A unit is never industry when it also names a university, hospital,
government body, public research centre or nonprofit (``NOT_INDUSTRY``). This
keeps out industry-named university units ("BP Institute, University of
Cambridge", "Unilever Centre ..., University of ...") and public research
centres that are legally companies (Forschungszentrum Jülich GmbH, NIWA Ltd,
national laboratories run by contractors). Industry-backed bodies named in
``KNOWN_ORGANISATIONS`` with ``always=True`` count even inside a university
unit (none at present).

What it does not claim
----------------------

* It reports affiliations as the paper lists them. It says nothing about
  what the author did, whether the tie was disclosed, or whether it affected
  the results.
* Before about 2011 most deposits repeat one combined affiliation string for
  every author, so the organisation can be tied to the study but not to a
  particular author. ``authors`` is then empty and ``per_author`` is False.
* Companies whose names carry no legal form and are not in
  ``KNOWN_ORGANISATIONS`` are missed.
"""
import re
from collections import OrderedDict
from functools import lru_cache

COMPANY = 'Company'
INDUSTRY_NONPROFIT = 'Industry Nonprofit'

# Families shown next to each organisation. Company families follow the
# periodic table (utils/funder_families.py) plus consulting, which funders
# rarely are but authors often are.
FAMILY_NAMES = {
    'co-oil-gas': 'Oil and gas',
    'co-chemicals': 'Chemicals',
    'co-consumer-pharma-agro': 'Consumer goods, pharma and agrochemicals',
    'co-tech-manufacturing': 'Tech, manufacturing and services',
    'co-utilities-water': 'Utilities and water',
    'co-mining-oil-sands': 'Mining and oil sands',
    'co-consulting': 'Consulting, engineering and testing',
    'inp-research': 'Industry research institutes and funds',
    'inp-associations': 'Trade associations',
}

# (canonical name, type, family, pattern). Patterns are case-sensitive unless
# they start with (?i), and are searched in one organisation unit.
_KNOWN = [
    # Industry-backed research bodies and trade associations.
    ('Health Effects Institute', INDUSTRY_NONPROFIT, 'inp-research', r'\bHealth Effects Institute\b'),
    ('Electric Power Research Institute', INDUSTRY_NONPROFIT, 'inp-research',
     r'(?<!Korea )(?<!China )(?<!Chinese )\bElectric Power Research Institute\b|\bEPRI\b'),
    ('Gas Technology Institute', INDUSTRY_NONPROFIT, 'inp-research', r'\bGas (Technology|Research) Institute\b'),
    ('Coordinating Research Council', INDUSTRY_NONPROFIT, 'inp-research', r'\bCoordinating Research Council\b'),
    ('National Council for Air and Stream Improvement', INDUSTRY_NONPROFIT, 'inp-research',
     r'(?i)\bNational Council (of the Paper Industry )?for Air and Stream Improvement\b|\bNCASI\b'),
    ('Research Institute for Fragrance Materials', INDUSTRY_NONPROFIT, 'inp-research',
     r'(?i)\bResearch Institute for Fragrance Materials\b|\bRIFM\b'),
    ('ILSI Health and Environmental Sciences Institute', INDUSTRY_NONPROFIT, 'inp-research',
     r'(?i)\bInternational Life Sciences? Institute\b|\bILSI\b|\bHealth and Environmental Sciences Institute\b'),
    ('ECETOC', INDUSTRY_NONPROFIT, 'inp-research',
     r'(?i)\bECETOC\b|\bEuropean Cent(re|er) for (the )?Ecotoxicology and Toxicology of Chemicals\b'),
    ('Concawe', INDUSTRY_NONPROFIT, 'inp-associations', r'(?i)\bConcawe\b'),
    ('European Chemical Industry Council', INDUSTRY_NONPROFIT, 'inp-associations',
     r'(?i)\bCefic\b|\bEuropean Chemical Industry Council\b'),
    ('American Chemistry Council', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bAmerican Chemistry Council\b|\bChlorine Chemistry Council\b|\bAmerican Plastics Council\b'),
    ('American Petroleum Institute', INDUSTRY_NONPROFIT, 'inp-associations', r'\bAmerican Petroleum Institute\b'),
    ('Nickel Producers Environmental Research Association', INDUSTRY_NONPROFIT, 'inp-associations',
     r'(?i)\bNickel Producers Environmental Research Association\b|\bNiPERA\b|\bNickel Institute\b'),
    ('International Copper Association', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bInternational Copper Association\b|\bEuropean Copper Institute\b|\bCopper Development Association\b'),
    ('International Zinc Association', INDUSTRY_NONPROFIT, 'inp-associations', r'\bInternational Zinc Association\b'),
    ('International Lead Zinc Research Organization', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bInternational Lead (Zinc Research Organi[sz]ation|Association)\b|\bILZRO\b'),
    ('Cobalt Institute', INDUSTRY_NONPROFIT, 'inp-associations', r'\bCobalt (Development )?Institute\b'),
    ('Eurometaux', INDUSTRY_NONPROFIT, 'inp-associations', r'\bEurometaux\b'),
    ('International Aluminium Institute', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bInternational Alumin(i)?um Institute\b'),
    ('PlasticsEurope', INDUSTRY_NONPROFIT, 'inp-associations', r'(?i)\bPlastics ?Europe\b'),
    ('Plastics Industry Association', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\b(Society of the Plastics Industry|Plastics Industry Association)\b'),
    ('American Cleaning Institute', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bAmerican Cleaning Institute\b|\bSoap and Detergent Association\b'),
    ('Personal Care Products Council', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bPersonal Care Products Council\b|\bCosmetic, Toiletry,? and Fragrance Association\b'),
    ('CropLife', INDUSTRY_NONPROFIT, 'inp-associations', r'\bCropLife\b|\bEuropean Crop Protection Association\b'),
    ('Halogenated Solvents Industry Alliance', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bHalogenated Solvents Industry Alliance\b'),
    ('Centre Européen des Silicones', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bCentre Europ[ée]en des Silicones\b|\bSilicones Environmental,? Health,? and Safety (Center|Council)\b'),
    ('Canada’s Oil Sands Innovation Alliance', INDUSTRY_NONPROFIT, 'inp-research',
     r'\bOil Sands Innovation Alliance\b|\bCOSIA\b'),
    ('Petroleum Technology Alliance Canada', INDUSTRY_NONPROFIT, 'inp-research',
     r'\bPetroleum Technology Alliance\b'),
    ('Canadian Association of Petroleum Producers', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bCanadian Association of Petroleum Producers\b'),
    ('International Association of Oil and Gas Producers', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bInternational Association of Oil (and|&) Gas Producers\b'),
    ('Wood Buffalo Environmental Association', INDUSTRY_NONPROFIT, 'inp-research',
     r'\bWood Buffalo Environmental Association\b'),
    ('FPInnovations', INDUSTRY_NONPROFIT, 'inp-research', r'\bFPInnovations\b'),
    ('UK Water Industry Research', INDUSTRY_NONPROFIT, 'inp-research', r'\bUK Water Industry Research\b'),
    ('Manufacturers of Emission Controls Association', INDUSTRY_NONPROFIT, 'inp-associations',
     r'\bManufacturers of Emission Controls Association\b'),
    ('Portland Cement Association', INDUSTRY_NONPROFIT, 'inp-associations', r'\bPortland Cement Association\b'),
    ('Semiconductor Research Corporation', INDUSTRY_NONPROFIT, 'inp-research',
     r'\bSemiconductor Research Corporation\b'),
    ('Verband der Chemischen Industrie', INDUSTRY_NONPROFIT, 'inp-associations', r'\bVerband der Chemischen Industrie\b'),
    ('Fuels Institute', INDUSTRY_NONPROFIT, 'inp-associations', r'\bFuels Institute\b'),

    # Oil and gas.
    ('ExxonMobil', COMPANY, 'co-oil-gas', r'(?i)\bExxon ?Mobil\b|\bExxon\b|\bMobil (Oil|Research|Technology)\b'),
    ('Chevron', COMPANY, 'co-oil-gas', r'\bChevron\b|\bChevronTexaco\b|\bTexaco\b'),
    ('Shell', COMPANY, 'co-oil-gas', r'\bShell\b(?! ?fish)|\bSHELL\b'),
    ('BP', COMPANY, 'co-oil-gas', r'\bBP\b(?![\s\-.]*(\d|no\b|[A-Z]\d))(?! Institute)|\bBritish Petroleum\b|\bAmoco\b'),
    ('TotalEnergies', COMPANY, 'co-oil-gas',
     r'\bTotal ?Energies\b|\bTOTAL\b(?= (S\.?A|E&P|Research))|\bTotal (S\.?A\.?|SE|E&P|Research|Petrochemicals|'
     r'Raffinage|Marketing|Fina|Exploration|Refining|Gas|Energies|Corporate)\b|\bTotalFinaElf\b|\bElf Aquitaine\b'),
    ('Eni', COMPANY, 'co-oil-gas', r'\bEni S\.?p\.?A\b|\bENI S\.?p\.?A\b|\bEni (Research|Natural Energy)\b'),
    ('Equinor', COMPANY, 'co-oil-gas', r'\bEquinor\b|\bStatoil(Hydro)?\b'),
    ('ConocoPhillips', COMPANY, 'co-oil-gas', r'\bConocoPhillips\b|\bConoco\b|\bPhillips Petroleum\b'),
    ('Saudi Aramco', COMPANY, 'co-oil-gas', r'(?i)\bAramco\b'),
    ('Sinopec', COMPANY, 'co-oil-gas', r'(?i)\bSinopec\b|\bChina Petroleum (&|and) Chemical\b'),
    # Named as their state-owned parents, as funders are (utils/funder_merges.py).
    ('China National Petroleum Corporation', COMPANY, 'co-oil-gas',
     r'(?i)\bPetroChina\b|\bChina National Petroleum\b|\bCNPC\b'),
    ('China National Offshore Oil Corporation', COMPANY, 'co-oil-gas', r'\bCNOOC\b|\bChina National Offshore Oil\b'),
    ('Petrobras', COMPANY, 'co-oil-gas', r'(?i)\bPetrobras\b|\bPetr[oó]leo Brasileiro\b'),
    ('Repsol', COMPANY, 'co-oil-gas', r'(?i)\bRepsol\b'),
    ('Pemex', COMPANY, 'co-oil-gas', r'\bPEMEX\b|\bPemex\b|\bPetr[oó]leos Mexicanos\b'),
    ('Petronas', COMPANY, 'co-oil-gas', r'(?i)\bPetronas\b'),
    ('Occidental Petroleum', COMPANY, 'co-oil-gas', r'\bOccidental (Petroleum|Oil)\b|\bOxy (USA|Inc)\b'),
    ('Marathon', COMPANY, 'co-oil-gas', r'\bMarathon (Oil|Petroleum)\b'),
    ('Hess Corporation', COMPANY, 'co-oil-gas', r'\bHess Corporation\b'),
    ('Anadarko Petroleum', COMPANY, 'co-oil-gas', r'\bAnadarko\b'),
    ('Halliburton', COMPANY, 'co-oil-gas', r'\bHalliburton\b'),
    ('Schlumberger', COMPANY, 'co-oil-gas', r'\bSchlumberger\b|\bSLB\b'),
    ('Baker Hughes', COMPANY, 'co-oil-gas', r'\bBaker Hughes\b'),
    ('Encana', COMPANY, 'co-oil-gas', r'\bEncana\b|\bOvintiv\b'),
    ('Enbridge', COMPANY, 'co-oil-gas', r'\bEnbridge\b'),
    ('Cheniere Energy', COMPANY, 'co-oil-gas', r'\bCheniere\b'),
    ('Kinder Morgan', COMPANY, 'co-oil-gas', r'\bKinder Morgan\b'),
    ('Valero', COMPANY, 'co-oil-gas', r'\bValero\b'),
    ('Phillips 66', COMPANY, 'co-oil-gas', r'\bPhillips 66\b'),
    ('Devon Energy', COMPANY, 'co-oil-gas', r'\bDevon Energy\b'),
    ('Chesapeake Energy', COMPANY, 'co-oil-gas', r'\bChesapeake Energy\b'),
    ('Southwestern Energy', COMPANY, 'co-oil-gas', r'\bSouthwestern Energy\b'),
    ('Pioneer Natural Resources', COMPANY, 'co-oil-gas', r'\bPioneer Natural Resources\b'),
    ('Cenovus Energy', COMPANY, 'co-oil-gas', r'\bCenovus\b'),
    ('Husky Energy', COMPANY, 'co-oil-gas', r'\bHusky (Energy|Oil)\b'),
    ('Petro-Canada', COMPANY, 'co-oil-gas', r'\bPetro-Canada\b'),
    ('Woodside', COMPANY, 'co-oil-gas', r'\bWoodside (Energy|Petroleum)\b'),
    ('Neste', COMPANY, 'co-oil-gas', r'\bNeste (Oil|Oyj|Corporation|Jacobs)\b|\bNeste\b(?=,)'),
    ('OMV', COMPANY, 'co-oil-gas', r'\bOMV\b'),
    ('Gazprom', COMPANY, 'co-oil-gas', r'(?i)\bGazprom\b'),
    ('ENEOS', COMPANY, 'co-oil-gas', r'\bENEOS\b|\bJX Nippon Oil\b|\bNippon Oil\b|\bJXTG\b'),
    ('Idemitsu Kosan', COMPANY, 'co-oil-gas', r'\bIdemitsu\b'),
    ('Cosmo Oil', COMPANY, 'co-oil-gas', r'\bCosmo Oil\b'),
    ('Sasol', COMPANY, 'co-oil-gas', r'(?i)\bSasol\b'),
    ('Indian Oil', COMPANY, 'co-oil-gas', r'\bIndian Oil Corporation\b'),
    ('SK Innovation', COMPANY, 'co-oil-gas', r'\bSK (Innovation|Energy|Corporation)\b'),
    ('GS Caltex', COMPANY, 'co-oil-gas', r'\bGS Caltex\b'),
    ('Suncor Energy', COMPANY, 'co-mining-oil-sands', r'\bSuncor\b'),
    ('Syncrude Canada', COMPANY, 'co-mining-oil-sands', r'\bSyncrude\b'),
    ('Imperial Oil', COMPANY, 'co-mining-oil-sands', r'\bImperial Oil\b'),
    ('Canadian Natural Resources', COMPANY, 'co-mining-oil-sands', r'\bCanadian Natural Resources\b'),

    # Chemicals.
    ('Dow', COMPANY, 'co-chemicals', r'\bDow\b(?! Jones)|\bDOW\b'),
    ('DuPont', COMPANY, 'co-chemicals', r'(?i)\bDu ?Pont\b'),
    ('Chemours', COMPANY, 'co-chemicals', r'(?i)\bChemours\b'),
    ('BASF', COMPANY, 'co-chemicals', r'\bBASF\b'),
    ('Bayer', COMPANY, 'co-consumer-pharma-agro', r'\bBayer\b(?! (Hochschule|Landesamt|State))'),
    ('3M', COMPANY, 'co-chemicals', r'\b3M\b'),
    ('Covestro', COMPANY, 'co-chemicals', r'\bCovestro\b'),
    ('Lanxess', COMPANY, 'co-chemicals', r'(?i)\bLanxess\b'),
    ('Evonik', COMPANY, 'co-chemicals', r'(?i)\bEvonik\b|\bDegussa\b'),
    ('Henkel', COMPANY, 'co-consumer-pharma-agro', r'\bHenkel\b'),
    ('Solvay', COMPANY, 'co-chemicals', r'\bSolvay\b(?! (Brussels|Business))|\bRhodia\b'),
    ('Arkema', COMPANY, 'co-chemicals', r'(?i)\bArkema\b|\bAtofina\b'),
    ('Clariant', COMPANY, 'co-chemicals', r'\bClariant\b'),
    ('Huntsman', COMPANY, 'co-chemicals', r'\bHuntsman (Corporation|Polyurethanes|International|Chemical)\b'),
    ('Celanese', COMPANY, 'co-chemicals', r'\bCelanese\b'),
    ('Eastman Chemical', COMPANY, 'co-chemicals', r'\bEastman (Chemical|Kodak)\b'),
    ('Albemarle', COMPANY, 'co-chemicals', r'\bAlbemarle (Corporation|Corp)\b'),
    ('Imperial Chemical Industries', COMPANY, 'co-chemicals', r'\bICI\b|\bImperial Chemical Industries\b'),
    ('AkzoNobel', COMPANY, 'co-chemicals', r'(?i)\bAkzo ?Nobel\b'),
    ('DSM', COMPANY, 'co-chemicals', r'\bDSM\b'),
    ('SABIC', COMPANY, 'co-chemicals', r'\bSABIC\b'),
    ('LyondellBasell', COMPANY, 'co-chemicals', r'\bLyondell'),
    ('INEOS', COMPANY, 'co-chemicals', r'(?i)\bINEOS\b'),
    ('Mitsubishi Chemical', COMPANY, 'co-chemicals', r'\bMitsubishi (Chemical|Gas Chemical)\b'),
    ('Mitsui Chemicals', COMPANY, 'co-chemicals', r'\bMitsui Chemicals\b'),
    ('Sumitomo Chemical', COMPANY, 'co-chemicals', r'\bSumitomo Chemical\b'),
    ('Asahi', COMPANY, 'co-chemicals', r'\bAsahi (Kasei|Glass)\b|\bAGC Inc\b'),
    ('Daikin', COMPANY, 'co-chemicals', r'\bDaikin\b'),
    ('Shin-Etsu', COMPANY, 'co-chemicals', r'\bShin-?Etsu\b'),
    ('Toray', COMPANY, 'co-chemicals', r'\bToray\b'),
    ('Kaneka', COMPANY, 'co-chemicals', r'\bKaneka\b'),
    ('Wacker Chemie', COMPANY, 'co-chemicals', r'\bWacker Chemie\b'),
    ('Air Products', COMPANY, 'co-chemicals', r'\bAir Products\b'),
    ('Linde', COMPANY, 'co-chemicals', r'\bLinde (AG|plc|Group|GmbH)\b|\bPraxair\b'),
    ('Air Liquide', COMPANY, 'co-chemicals', r'\bAir Liquide\b'),
    ('Honeywell', COMPANY, 'co-chemicals', r'\bHoneywell\b'),
    ('W. L. Gore & Associates', COMPANY, 'co-chemicals', r'\bW\. ?L\. Gore\b|\bGore (&|and) Associates\b'),
    ('Occidental Chemical', COMPANY, 'co-chemicals', r'\bOccidental Chemical\b|\bOxyChem\b'),
    ('Olin', COMPANY, 'co-chemicals', r'\bOlin Corporation\b'),
    ('Chemtura', COMPANY, 'co-chemicals', r'\bChemtura\b|\bGreat Lakes Chemical\b'),
    ('Ciba', COMPANY, 'co-chemicals', r'\bCiba\b'),
    ('Cabot', COMPANY, 'co-chemicals', r'\bCabot Corporation\b'),
    ('Kemira', COMPANY, 'co-chemicals', r'\bKemira\b'),
    ('Ecolab', COMPANY, 'co-chemicals', r'\bEcolab\b|\bNalco\b'),
    ('PPG Industries', COMPANY, 'co-chemicals', r'\bPPG Industries\b'),
    ('Calgon Carbon', COMPANY, 'co-chemicals', r'\bCalgon Carbon\b'),
    ('Sinochem', COMPANY, 'co-chemicals', r'(?i)\bSinochem\b|\bChemChina\b|\bChina National Chemical Corporation\b'),
    ('Zhejiang Juhua', COMPANY, 'co-chemicals', r'\bJuhua\b'),
    ('Dongyue Group', COMPANY, 'co-chemicals', r'\bDongyue\b'),
    ('Wanhua Chemical', COMPANY, 'co-chemicals', r'\bWanhua\b'),
    ('LG Chem', COMPANY, 'co-chemicals', r'\bLG Chem\b'),
    ('Johnson Matthey', COMPANY, 'co-chemicals', r'\bJohnson Matthey\b'),
    ('Umicore', COMPANY, 'co-chemicals', r'\bUmicore\b'),

    # Consumer goods, pharma and agrochemicals.
    ('Syngenta', COMPANY, 'co-consumer-pharma-agro', r'(?i)\bSyngenta\b'),
    ('Monsanto', COMPANY, 'co-consumer-pharma-agro', r'\bMonsanto\b'),
    ('Corteva', COMPANY, 'co-consumer-pharma-agro', r'\bCorteva\b|\bPioneer Hi-?Bred\b'),
    ('FMC Corporation', COMPANY, 'co-consumer-pharma-agro', r'\bFMC Corporation\b'),
    ('ADAMA', COMPANY, 'co-consumer-pharma-agro', r'\bADAMA\b|\bMakhteshim\b'),
    ('Nufarm', COMPANY, 'co-consumer-pharma-agro', r'\bNufarm\b'),
    ('Unilever', COMPANY, 'co-consumer-pharma-agro', r'(?i)\bUnilever\b'),
    ('Procter & Gamble', COMPANY, 'co-consumer-pharma-agro', r'\bProcter (&|and) Gamble\b|\bP&G\b'),
    ("L'Oréal", COMPANY, 'co-consumer-pharma-agro', r"(?i)\bL['’]Or[eé]al\b"),
    ('Nestlé', COMPANY, 'co-consumer-pharma-agro', r'\bNestl[eé]\b'),
    ('Givaudan', COMPANY, 'co-consumer-pharma-agro', r'\bGivaudan\b'),
    ('Firmenich', COMPANY, 'co-consumer-pharma-agro', r'\bFirmenich\b'),
    ('Symrise', COMPANY, 'co-consumer-pharma-agro', r'\bSymrise\b'),
    ('International Flavors & Fragrances', COMPANY, 'co-consumer-pharma-agro', r'\bInternational Flavors\b'),
    ('Colgate-Palmolive', COMPANY, 'co-consumer-pharma-agro', r'\bColgate\b'),
    ('Johnson & Johnson', COMPANY, 'co-consumer-pharma-agro', r'\bJohnson (&|and) Johnson\b'),
    ('Kimberly-Clark', COMPANY, 'co-consumer-pharma-agro', r'\bKimberly-Clark\b'),
    ('Clorox', COMPANY, 'co-consumer-pharma-agro', r'\bClorox\b'),
    ('S. C. Johnson & Son', COMPANY, 'co-consumer-pharma-agro', r'\bS\. ?C\. Johnson\b|\bSC Johnson\b'),
    ('Reckitt', COMPANY, 'co-consumer-pharma-agro', r'\bReckitt\b'),
    ('Danone', COMPANY, 'co-consumer-pharma-agro', r'\bDanone\b'),
    ('Coca-Cola', COMPANY, 'co-consumer-pharma-agro', r'\bCoca-?Cola\b'),
    ('PepsiCo', COMPANY, 'co-consumer-pharma-agro', r'\bPepsiCo\b'),
    ('Cargill', COMPANY, 'co-consumer-pharma-agro', r'\bCargill\b'),
    ('Archer Daniels Midland', COMPANY, 'co-consumer-pharma-agro', r'\bArcher Daniels Midland\b'),
    ('AstraZeneca', COMPANY, 'co-consumer-pharma-agro', r'(?i)\bAstraZeneca\b|\bZeneca\b'),
    ('Pfizer', COMPANY, 'co-consumer-pharma-agro', r'\bPfizer\b'),
    ('Novartis', COMPANY, 'co-consumer-pharma-agro', r'\bNovartis\b'),
    ('Roche', COMPANY, 'co-consumer-pharma-agro', r'\bHoffmann-La Roche\b|\bRoche (Pharma|Diagnostics|Ltd|AG|Innovation)\b'),
    ('Sanofi', COMPANY, 'co-consumer-pharma-agro', r'\bSanofi\b|\bAventis\b'),
    ('GSK', COMPANY, 'co-consumer-pharma-agro', r'\bGlaxoSmithKline\b|\bGSK\b|\bGlaxo\b'),
    ('Merck', COMPANY, 'co-consumer-pharma-agro', r'\bMerck\b'),
    ('Eli Lilly', COMPANY, 'co-consumer-pharma-agro', r'\bEli Lilly\b'),
    ('Bristol-Myers Squibb', COMPANY, 'co-consumer-pharma-agro', r'\bBristol-?Myers\b'),
    ('AbbVie', COMPANY, 'co-consumer-pharma-agro', r'\bAbbVie\b|\bAbbott Laboratories\b'),
    ('Amgen', COMPANY, 'co-consumer-pharma-agro', r'\bAmgen\b'),
    ('Genentech', COMPANY, 'co-consumer-pharma-agro', r'\bGenentech\b'),
    ('Novo Nordisk', COMPANY, 'co-consumer-pharma-agro', r'\bNovo Nordisk\b|\bNovozymes\b'),
    ('Boehringer Ingelheim', COMPANY, 'co-consumer-pharma-agro', r'\bBoehringer\b'),
    ('Philip Morris', COMPANY, 'co-consumer-pharma-agro', r'\bPhilip Morris\b|\bAltria\b'),
    ('British American Tobacco', COMPANY, 'co-consumer-pharma-agro', r'\bBritish American Tobacco\b'),
    ('Japan Tobacco', COMPANY, 'co-consumer-pharma-agro', r'\bJapan Tobacco\b'),
    ('Tetra Pak', COMPANY, 'co-consumer-pharma-agro', r'\bTetra Pak\b'),
    ('IKEA', COMPANY, 'co-consumer-pharma-agro', r'\bIKEA\b'),
    ('Walmart', COMPANY, 'co-consumer-pharma-agro', r'\bWal-?[Mm]art\b'),
    ('Nike', COMPANY, 'co-consumer-pharma-agro', r'\bNike,? Inc\b'),

    # Tech, manufacturing and services.
    ('Ford Motor Company', COMPANY, 'co-tech-manufacturing', r'\bFord (Motor|Research|Forschungszentrum)\b'),
    ('General Motors', COMPANY, 'co-tech-manufacturing', r'\bGeneral Motors\b'),
    ('Toyota', COMPANY, 'co-tech-manufacturing', r'\bToyota\b(?!-shi| City| Technological| National College)'),
    ('Honda', COMPANY, 'co-tech-manufacturing', r'\bHonda (R&D|Motor|Research)\b'),
    ('Nissan', COMPANY, 'co-tech-manufacturing', r'\bNissan\b'),
    ('Hyundai', COMPANY, 'co-tech-manufacturing', r'\bHyundai\b'),
    ('Volkswagen', COMPANY, 'co-tech-manufacturing', r'\bVolkswagen\b'),
    ('BMW', COMPANY, 'co-tech-manufacturing', r'\bBMW\b'),
    ('Daimler', COMPANY, 'co-tech-manufacturing', r'\bDaimler\b|\bMercedes-Benz\b'),
    ('Volvo', COMPANY, 'co-tech-manufacturing', r'\bVolvo\b'),
    ('Renault', COMPANY, 'co-tech-manufacturing', r'\bRenault\b'),
    ('Stellantis', COMPANY, 'co-tech-manufacturing', r'\bPSA Peugeot\b|\bStellantis\b|\bFiat\b'),
    ('Tesla', COMPANY, 'co-tech-manufacturing', r'\bTesla,? Inc\b|\bTesla Motors\b'),
    ('Cummins', COMPANY, 'co-tech-manufacturing', r'\bCummins\b'),
    ('Caterpillar', COMPANY, 'co-tech-manufacturing', r'\bCaterpillar\b'),
    ('Bosch', COMPANY, 'co-tech-manufacturing', r'\bRobert Bosch\b|\bBosch\b(?! Institute)'),
    ('Corning', COMPANY, 'co-tech-manufacturing', r'\bCorning (Incorporated|Inc)\b'),
    ('General Electric', COMPANY, 'co-tech-manufacturing',
     r'\bGeneral Electric\b|\bGE (Global Research|Research|Healthcare|Water|Power|Energy|Aviation|Vernova)\b'),
    ('Siemens', COMPANY, 'co-tech-manufacturing', r'\bSiemens\b'),
    ('ABB', COMPANY, 'co-tech-manufacturing', r'\bABB\b'),
    ('Philips', COMPANY, 'co-tech-manufacturing', r'\bPhilips (Research|Electronics|Healthcare|Lighting)\b|\bKoninklijke Philips\b'),
    ('Samsung', COMPANY, 'co-tech-manufacturing', r'(?i)\bSamsung\b(?! Medical Center| Hospital)'),
    ('LG Electronics', COMPANY, 'co-tech-manufacturing', r'\bLG (Electronics|Display|Energy Solution)\b'),
    ('SK hynix', COMPANY, 'co-tech-manufacturing', r'\bSK hynix\b|\bHynix\b'),
    ('Intel', COMPANY, 'co-tech-manufacturing', r'\bIntel Corporation\b|\bIntel Labs\b'),
    ('IBM', COMPANY, 'co-tech-manufacturing', r'\bIBM\b'),
    ('Microsoft', COMPANY, 'co-tech-manufacturing', r'\bMicrosoft\b'),
    ('Google', COMPANY, 'co-tech-manufacturing', r'\bGoogle\b'),
    ('Apple', COMPANY, 'co-tech-manufacturing', r'\bApple,? Inc\b'),
    ('Amazon', COMPANY, 'co-tech-manufacturing', r'\bAmazon (Web Services|\.com|Inc)\b'),
    ('Meta', COMPANY, 'co-tech-manufacturing', r'\bFacebook\b|\bMeta Platforms\b'),
    ('Huawei', COMPANY, 'co-tech-manufacturing', r'(?i)\bHuawei\b'),
    ('Tencent', COMPANY, 'co-tech-manufacturing', r'(?i)\bTencent\b'),
    ('Alibaba', COMPANY, 'co-tech-manufacturing', r'(?i)\bAlibaba\b'),
    ('Baidu', COMPANY, 'co-tech-manufacturing', r'(?i)\bBaidu\b'),
    ('Hitachi', COMPANY, 'co-tech-manufacturing', r'\bHitachi\b'),
    ('Toshiba', COMPANY, 'co-tech-manufacturing', r'\bToshiba\b'),
    ('Panasonic', COMPANY, 'co-tech-manufacturing', r'\bPanasonic\b|\bMatsushita\b'),
    ('Sony', COMPANY, 'co-tech-manufacturing', r'\bSony\b'),
    ('Canon', COMPANY, 'co-tech-manufacturing', r'\bCanon (Inc|Medical)\b'),
    ('Mitsubishi', COMPANY, 'co-tech-manufacturing', r'\bMitsubishi (Heavy|Electric|Materials|Corporation|Research)\b'),
    ('Boeing', COMPANY, 'co-tech-manufacturing', r'\bBoeing\b'),
    ('Airbus', COMPANY, 'co-tech-manufacturing', r'\bAirbus\b'),
    ('Rolls-Royce', COMPANY, 'co-tech-manufacturing', r'\bRolls-Royce\b'),
    ('Lockheed Martin', COMPANY, 'co-tech-manufacturing', r'\bLockheed\b'),
    ('Agilent Technologies', COMPANY, 'co-tech-manufacturing', r'\bAgilent\b'),
    ('Thermo Fisher Scientific', COMPANY, 'co-tech-manufacturing', r'\bThermo (Fisher|Scientific|Electron|Finnigan)\b'),
    ('Waters Corporation', COMPANY, 'co-tech-manufacturing', r'\bWaters (Corporation|Corp)\b'),
    ('Shimadzu', COMPANY, 'co-tech-manufacturing', r'\bShimadzu\b'),
    ('Bruker', COMPANY, 'co-tech-manufacturing', r'\bBruker\b'),
    ('SCIEX', COMPANY, 'co-tech-manufacturing', r'(?i)\bSCIEX\b|\bApplied Biosystems\b'),
    ('PerkinElmer', COMPANY, 'co-tech-manufacturing', r'(?i)\bPerkin ?Elmer\b'),
    ('Horiba', COMPANY, 'co-tech-manufacturing', r'(?i)\bHoriba\b'),
    ('Picarro', COMPANY, 'co-tech-manufacturing', r'\bPicarro\b'),
    ('Aerodyne Research', COMPANY, 'co-tech-manufacturing', r'\bAerodyne\b'),
    ('Los Gatos Research', COMPANY, 'co-tech-manufacturing', r'\bLos Gatos Research\b'),
    ('TSI Incorporated', COMPANY, 'co-tech-manufacturing', r'\bTSI (Inc|Incorporated)\b'),
    ('Tofwerk', COMPANY, 'co-tech-manufacturing', r'(?i)\bTofwerk\b'),
    ('Ionicon Analytik', COMPANY, 'co-tech-manufacturing', r'(?i)\bIonicon\b'),
    ('Illumina', COMPANY, 'co-tech-manufacturing', r'\bIllumina\b'),
    ('Xylem', COMPANY, 'co-tech-manufacturing', r'\bXylem\b'),
    ('Hach', COMPANY, 'co-tech-manufacturing', r'\bHach (Company|Co)\b'),
    ('Teledyne', COMPANY, 'co-tech-manufacturing', r'\bTeledyne\b'),
    ('Wellington Laboratories', COMPANY, 'co-tech-manufacturing', r'\bWellington Laboratories\b'),
    ('Waste Management', COMPANY, 'co-tech-manufacturing', r'\bWaste Management,? Inc\b'),
    ('Republic Services', COMPANY, 'co-tech-manufacturing', r'\bRepublic Services\b'),
    ('Covanta', COMPANY, 'co-tech-manufacturing', r'\bCovanta\b'),
    ('Nippon Steel', COMPANY, 'co-mining-oil-sands', r'\bNippon Steel\b'),
    ('POSCO', COMPANY, 'co-mining-oil-sands', r'\bPOSCO\b'),
    ('ArcelorMittal', COMPANY, 'co-mining-oil-sands', r'\bArcelor'),
    ('Tata Steel', COMPANY, 'co-mining-oil-sands', r'\bTata Steel\b'),
    ('Baowu Steel', COMPANY, 'co-mining-oil-sands', r'\bBaosteel\b|\bBaowu\b'),

    # Utilities and water.
    ('Southern Company', COMPANY, 'co-utilities-water', r'\bSouthern Company\b'),
    ('Duke Energy', COMPANY, 'co-utilities-water', r'\bDuke Energy\b'),
    ('Exelon', COMPANY, 'co-utilities-water', r'\bExelon\b'),
    ('Dominion Energy', COMPANY, 'co-utilities-water', r'\bDominion (Energy|Resources)\b'),
    ('EDF', COMPANY, 'co-utilities-water', r'\bElectricit[eé] de France\b|\bEDF (R&D|Energy|Lab|Renewables|S\.?A|Group|CEIDRE|DTG)\b'),
    ('Engie', COMPANY, 'co-utilities-water', r'(?i)\bEngie\b|\bGDF Suez\b'),
    ('Veolia', COMPANY, 'co-utilities-water', r'(?i)\bVeolia\b'),
    ('Suez', COMPANY, 'co-utilities-water', r'\bSuez (Environnement|Environment|Eau|Water|International|Treatment|Groupe)\b|\bSUEZ\b'),
    ('E.ON', COMPANY, 'co-utilities-water', r'\bE\.ON\b'),
    ('RWE', COMPANY, 'co-utilities-water', r'\bRWE\b'),
    ('Vattenfall', COMPANY, 'co-utilities-water', r'\bVattenfall\b'),
    ('Enel', COMPANY, 'co-utilities-water', r'\bEnel\b'),
    ('Iberdrola', COMPANY, 'co-utilities-water', r'\bIberdrola\b'),
    ('Hydro-Québec', COMPANY, 'co-utilities-water', r'\bHydro-Qu[eé]bec\b'),
    ('Ontario Power Generation', COMPANY, 'co-utilities-water', r'\bOntario Power Generation\b'),
    ('State Grid', COMPANY, 'co-utilities-water', r'(?i)\bState Grid\b'),
    ('China Three Gorges', COMPANY, 'co-utilities-water', r'\bChina Three Gorges\b'),
    ('China Huaneng', COMPANY, 'co-utilities-water', r'\bHuaneng\b'),
    ('China Datang', COMPANY, 'co-utilities-water', r'\bDatang\b'),
    ('China Energy Investment', COMPANY, 'co-utilities-water', r'\bChina Energy Investment\b|\bShenhua\b'),
    ('TEPCO', COMPANY, 'co-utilities-water', r'\bTokyo Electric Power\b|\bTEPCO\b'),
    ('Kansai Electric Power', COMPANY, 'co-utilities-water', r'\bKansai Electric\b'),
    ('KEPCO', COMPANY, 'co-utilities-water', r'\bKorea Electric Power\b|\bKEPCO\b'),
    ('Pacific Gas and Electric', COMPANY, 'co-utilities-water', r'\bPacific Gas (and|&) Electric\b|\bPG&E\b'),
    ('Southern California Edison', COMPANY, 'co-utilities-water', r'\bSouthern California Edison\b'),
    ('EPCOR', COMPANY, 'co-utilities-water', r'\bEPCOR\b'),
    ('Idaho Power', COMPANY, 'co-utilities-water', r'\bIdaho Power\b'),
    ('Sydney Water', COMPANY, 'co-utilities-water', r'\bSydney Water\b'),
    ('Water Corporation of Western Australia', COMPANY, 'co-utilities-water', r'(?<!SA )(?<!Sydney )(?<!Australian )(?<!Hunter )\bWater Corporation\b(?! of America)'),
    ('SA Water', COMPANY, 'co-utilities-water', r'\bSA Water\b|\bSouth Australian Water\b'),
    ('Melbourne Water', COMPANY, 'co-utilities-water', r'\bMelbourne Water\b'),
    ('Thames Water', COMPANY, 'co-utilities-water', r'\bThames Water\b'),
    ('Anglian Water', COMPANY, 'co-utilities-water', r'\bAnglian Water\b'),
    ('Severn Trent', COMPANY, 'co-utilities-water', r'\bSevern Trent\b'),
    ('United Utilities', COMPANY, 'co-utilities-water', r'\bUnited Utilities\b'),
    ('Yorkshire Water', COMPANY, 'co-utilities-water', r'\bYorkshire Water\b'),
    ('American Water', COMPANY, 'co-utilities-water', r'\bAmerican Water\b(?! Works Association)|\bAmerican Water Works (Company|Service)\b'),

    # Mining.
    ('Rio Tinto', COMPANY, 'co-mining-oil-sands', r'(?i)\bRio Tinto\b|\bAlcan\b'),
    ('BHP', COMPANY, 'co-mining-oil-sands', r'\bBHP\b'),
    ('Vale', COMPANY, 'co-mining-oil-sands', r'\bVale (S\.?A|Inco|Canada|Base Metals)\b|\bInco Limited\b|\bInco Ltd\b'),
    ('Glencore', COMPANY, 'co-mining-oil-sands', r'\bGlencore\b|\bXstrata\b'),
    ('Anglo American', COMPANY, 'co-mining-oil-sands', r'\bAnglo American\b'),
    ('Teck Resources', COMPANY, 'co-mining-oil-sands', r'\bTeck (Resources|Cominco|Metals|Coal)\b'),
    ('Barrick Gold', COMPANY, 'co-mining-oil-sands', r'\bBarrick\b'),
    ('Newmont', COMPANY, 'co-mining-oil-sands', r'\bNewmont\b'),
    ('Freeport-McMoRan', COMPANY, 'co-mining-oil-sands', r'\bFreeport-McMoRan\b'),
    ('Cameco', COMPANY, 'co-mining-oil-sands', r'\bCameco\b'),
    ('Alcoa', COMPANY, 'co-mining-oil-sands', r'\bAlcoa\b'),
    ('Codelco', COMPANY, 'co-mining-oil-sands', r'\bCodelco\b'),
    ('Boliden', COMPANY, 'co-mining-oil-sands', r'\bBoliden\b'),
    ('Norsk Hydro', COMPANY, 'co-mining-oil-sands', r'\bNorsk Hydro\b|\bHydro Aluminium\b'),
    ('Peabody Energy', COMPANY, 'co-mining-oil-sands', r'\bPeabody Energy\b'),

    # Consulting, engineering and testing.
    ('Exponent', COMPANY, 'co-consulting', r'\bExponent\b'),
    ('Gradient', COMPANY, 'co-consulting', r'\bGradient (Corporation|Corp)\b|^Gradient$'),
    ('ToxStrategies', COMPANY, 'co-consulting', r'\bToxStrategies\b'),
    ('ChemRisk', COMPANY, 'co-consulting', r'\bChemRisk\b'),
    ('Ramboll', COMPANY, 'co-consulting', r'(?i)\bRamb[oø]ll\b|\bENVIRON (International|Corporation|Corp|Germany|UK)\b'),
    ('Arcadis', COMPANY, 'co-consulting', r'(?i)\bArcadis\b'),
    ('AECOM', COMPANY, 'co-consulting', r'\bAECOM\b|\bURS (Corporation|Corp)\b'),
    ('Jacobs', COMPANY, 'co-consulting', r'\bJacobs (Engineering|Technology|Inc)\b|\bCH2M\b'),
    ('Geosyntec Consultants', COMPANY, 'co-consulting', r'(?i)\bGeosyntec\b'),
    ('Tetra Tech', COMPANY, 'co-consulting', r'\bTetra Tech\b'),
    ('Golder Associates', COMPANY, 'co-consulting', r'\bGolder\b'),
    ('Stantec', COMPANY, 'co-consulting', r'\bStantec\b'),
    ('WSP', COMPANY, 'co-consulting', r'\bWSP\b|\bParsons Brinckerhoff\b'),
    ('Wood', COMPANY, 'co-consulting', r'\bAmec Foster Wheeler\b|\bAMEC\b|\bWood (Group|plc|Environment)\b'),
    ('Haley & Aldrich', COMPANY, 'co-consulting', r'\bHaley (&|and) Aldrich\b'),
    ('Environmental Resources Management', COMPANY, 'co-consulting', r'\bEnvironmental Resources Management\b'),
    ('Integral Consulting', COMPANY, 'co-consulting', r'\bIntegral Consulting\b'),
    ('Intrinsik', COMPANY, 'co-consulting', r'\bIntrinsik\b|\bCantox\b'),
    ('ICF', COMPANY, 'co-consulting', r'\bICF (International|Consulting|Incorporated|Inc)\b|^ICF$'),
    ('Abt Associates', COMPANY, 'co-consulting', r'\bAbt Associates\b'),
    ('Eastern Research Group', COMPANY, 'co-consulting', r'\bEastern Research Group\b'),
    ('Sonoma Technology', COMPANY, 'co-consulting', r'\bSonoma Technology\b'),
    ('Ricardo', COMPANY, 'co-consulting', r'\bRicardo(-AEA| AEA| Energy| plc| Inc)\b'),
    ('Anchor QEA', COMPANY, 'co-consulting', r'\bAnchor QEA\b'),
    ('Brown and Caldwell', COMPANY, 'co-consulting', r'\bBrown (and|&) Caldwell\b'),
    ('Carollo Engineers', COMPANY, 'co-consulting', r'\bCarollo\b'),
    ('Hazen and Sawyer', COMPANY, 'co-consulting', r'\bHazen (and|&) Sawyer\b'),
    ('Black & Veatch', COMPANY, 'co-consulting', r'\bBlack (&|and) Veatch\b'),
    ('Kennedy/Jenks Consultants', COMPANY, 'co-consulting', r'\bKennedy/?Jenks\b'),
    ('Parsons', COMPANY, 'co-consulting', r'\bParsons (Corporation|Engineering|Inc)\b'),
    ('Shaw Environmental', COMPANY, 'co-consulting', r'\bShaw (Environmental|Group)\b'),
    ('Weston Solutions', COMPANY, 'co-consulting', r'\bWeston Solutions\b|\bRoy F\. Weston\b'),
    ('GHD', COMPANY, 'co-consulting', r'\bGHD\b'),
    ('SLR Consulting', COMPANY, 'co-consulting', r'\bSLR Consulting\b'),
    ('Cardno', COMPANY, 'co-consulting', r'\bCardno\b'),
    ('Mott MacDonald', COMPANY, 'co-consulting', r'\bMott MacDonald\b'),
    ('Atkins', COMPANY, 'co-consulting', r'\bWS ?Atkins\b|\bAtkins (Ltd|Global)\b'),
    ('Arup', COMPANY, 'co-consulting', r'\bArup\b'),
    ('COWI', COMPANY, 'co-consulting', r'\bCOWI\b'),
    ('Sweco', COMPANY, 'co-consulting', r'(?i)\bSweco\b'),
    ('DNV', COMPANY, 'co-consulting', r'\bDNV\b|\bDet Norske Veritas\b'),
    ("Lloyd's Register", COMPANY, 'co-consulting', r"\bLloyd['’]s Register\b"),
    ('LimnoTech', COMPANY, 'co-consulting', r'\bLimnoTech\b'),
    ('NewFields', COMPANY, 'co-consulting', r'\bNewFields\b'),
    ('Kleinfelder', COMPANY, 'co-consulting', r'\bKleinfelder\b'),
    ('Langan', COMPANY, 'co-consulting', r'\bLangan\b'),
    ('Exova', COMPANY, 'co-consulting', r'\bExova\b'),
    ('Intertek', COMPANY, 'co-consulting', r'\bIntertek\b'),
    ('Eurofins', COMPANY, 'co-consulting', r'\bEurofins\b'),
    ('SGS', COMPANY, 'co-consulting', r'\bSGS\b'),
    ('ALS', COMPANY, 'co-consulting', r'\bALS (Environmental|Laboratory|Global|Scandinavia|Limited|Canada|Czech)\b'),
    ('SGS AXYS Analytical Services', COMPANY, 'co-consulting', r'\bAXYS\b'),
    ('Pace Analytical', COMPANY, 'co-consulting', r'\bPace Analytical\b'),
    ('TestAmerica', COMPANY, 'co-consulting', r'\bTestAmerica\b'),
]

KNOWN_ORGANISATIONS = [
    (name, kind, family, re.compile(pattern)) for name, kind, family, pattern in _KNOWN
]


def _scoped(pattern):
    """A pattern with a leading (?i) turned into a group, so patterns can be joined."""
    return f'(?i:{pattern[4:]})' if pattern.startswith('(?i)') else f'(?:{pattern})'


# One search tells whether any known name is in a unit; most units have none.
_ANY_KNOWN = re.compile('|'.join(_scoped(pattern) for *_, pattern in _KNOWN))

# Words in a unit that make it not an industry affiliation even when a
# company name or legal form appears in it.
NOT_INDUSTRY = re.compile(
    r'(?i)'
    r'\buniversit|\bcollege\b|\bschool\b|\bhochschule\b|\bpolytechnic\b|\bpolitecnico\b|\binstitute of technology\b|'
    r'\bfaculty\b|\bhospital\b|\bmedical cent(er|re)\b|\bclinic\b|'
    r'\bministry\b|\bministerio\b|\bminist[eè]re\b|\bagency\b|\bgovernment\b|\bdepartment of (the )?(environment|'
    r'energy|agriculture|health|interior|defen[cs]e|ecology|natural resources|fish|water|conservation|'
    r'environmental)\b|\bcommission\b|\bcity of\b|\bcounty\b|\bmunicipal|\bstate of\b|'
    r'\bgeological survey\b|\bnational (laborator|lab\b|institute|research|cent(er|re)|park)|'
    r'\bacademy of sciences\b|\bacademia\b|\bacad[eé]mie\b|'
    r'\bhelmholtz\b|\bforschungszentrum\b|\bleibniz\b|\bmax[- ]planck\b|\bfraunhofer\b|'
    r'\bgerman research cent|\bcentre for materials and coastal research\b|\bhereon\b|\bUFZ\b|'
    r'\blight source\b|\bsynchrotron\b|\bRAND Corporation\b|\bUniversity Corporation\b|\bMITRE\b|'
    r'\bbattelle\b|\bresearch triangle institute\b|\bRTI International\b|\bsouthwest research institute\b|'
    r'\bSRI International\b|\bsavannah river\b|\bsandia\b|\bnational security\b|\bbrookhaven\b|'
    r'\blivermore\b|\blos alamos\b|\boak ridge\b|\bpacific northwest\b|\bidaho national\b|\bargonne\b|'
    r'\bbechtel (jacobs|national)\b|\bfermi\b|'
    r'\batomic energy of canada\b|\bcanadian nuclear laboratories\b|\bsellafield\b|\bnuclear decommissioning\b|'
    r'\bNIWA\b|\bnational institute of water (and|&) atmospheric\b|\bGNS Science\b|\blandcare research\b|'
    r'\bAgResearch\b|\bScion\b|\bplant (&|and) food research\b|\binstitute of environmental science and research\b|'
    r'\bcawthron\b|\bcrown research\b|\bVTT\b|\bSINTEF\b|\bdeltares\b|\bTNO\b|\beawag\b|\bempa\b|\bNILU\b|'
    r'\bCSIRO\b|\bCNRS\b|\bINRAE?\b|\bIfremer\b|\bINERIS\b|\bIRSTEA\b|\bBRGM\b|\bCEA\b|\bCSIC\b|\bCNR\b|'
    r'\benvironmental defense\b|\bnatural resources defense council\b|\bsilent spring\b|\bwoods hole\b|'
    r'\benvironmental working group\b|\bunion of concerned\b|\bsierra club\b|\bworld wildlife\b|\bWWF\b|'
    r'\bnature conservancy\b|\bconservation (international|society|law)\b|\bocean conservancy\b|'
    r'\bclean air task force\b|\bearthjustice\b|\bfoundation\b|\bstiftung\b|\bfondation\b|\bfundaci[oó]n\b|'
    r'\bmuseum\b|\bzoo\b|\baquarium\b|\bbotanic|\bsociety\b|\bj(ue|ü)lich\b|\bgemeinn|'
    r'\benvironmental science (&|and) research\b|\bforensic science\b|\bSRC,? Inc\b|\bsyracuse research\b|'
    r'\bRISE\b|\bResearch Institutes of Sweden\b|\bSwerim\b|\bIVL\b|\bcanadian light source\b|\bdiamond light\b|\bjoint research cent'
)

# Company legal forms, matched in one comma-separated part.
_LEGAL_FORM = re.compile(
    r'\b(Inc|Incorporated|LLC|L\.L\.C|LLP|Ltd|Limited|GmbH|Corp|Corporation|Company|plc|PLC|S\.A|S\.p\.A|SpA|'
    r'S\.r\.l|Srl|B\.V|BV|N\.V|A/S|ApS|AB|AG|K\.K|Pty|Oy|Oyj|S\.L|S\.A\.S|SAS|SARL|KG|Co)\b\.?'
)
# A part made only of a legal form ("Inc.", "Ltd.", "LLC"): the name is the part before it.
_ONLY_LEGAL_FORM = re.compile(
    r'^(Inc|Incorporated|LLC|L\.L\.C|LLP|Ltd|Limited|GmbH|plc|PLC|S\.A|S\.p\.A|B\.V|N\.V|A/S|AG|K\.K|Pty Ltd|'
    r'Oy|Oyj|S\.L|SAS|SARL|Co\.,? Ltd|Corp)\.?(\s*\(.*\))?$'
)
# Legal-form words that are also parts of addresses or other words.
_FALSE_FORMS = re.compile(
    r'\b\d{4} ?[A-Z]{2}\b|\bS\.A\.R\b|\bCo\. (Cork|Dublin|Kildare|Galway|Down|Antrim|Wexford|Wicklow|Meath|'
    r'Kerry|Clare|Mayo|Sligo|Donegal|Tyrone|Derry|Londonderry|Armagh|Fermanagh|Limerick|Waterford|Tipperary|'
    r'Kilkenny|Laois|Offaly|Westmeath|Louth|Monaghan|Cavan|Leitrim|Roscommon|Longford|Carlow)\b|'
    r'\bCompanys\b|\bAG\b(?= ?(Groningen|Wageningen|Amsterdam|Utrecht|Delft|Leiden|Nijmegen|Eindhoven))|'
    r'\bAB\d|\bAB [A-Z]\d|\bKG\b(?=\s*\d)|\bU\.S\.A\b|\bS\.L\.P\b|\bSAS Nagar\b|\bBox AB\b|'
    r'\bS\.A\.?(?=,? *\d{4}\b)|\bAdelaide,? S\.A\b|\bHong Kong S\.A\.R\b'
)
# Parts that are addresses, not organisation names.
_ADDRESS_PART = re.compile(r'\d|\b(street|st\.|road|rd\.|avenue|ave\.|blvd|suite|drive|box)\b', re.IGNORECASE)

_UNIT_SPLIT = re.compile(
    r';|,\s+and\s+|\s+and\s+(?=(?:the\s+)?(?:Department|Dept\.|School|Laboratory|Institute)\b)'
)
# Older deposits join several organisations with plain commas. A part that
# ends an address (a postal code, a P.O. box, a country) closes one
# organisation, so the next part starts another.
_COUNTRY = re.compile(
    r'^(USA|U\.S\.A\.?|U\.S\.|United States( of America)?|Canada|(P\. ?R\. ?|People.s Republic of )?China|Japan|'
    r'(South |Republic of )?Korea|Germany|France|U\.K\.|UK|United Kingdom|England|Scotland|Wales|'
    r'(The )?Netherlands|Switzerland|Sweden|Norway|Denmark|Finland|Italy|Spain|Portugal|Australia|'
    r'New Zealand|Belgium|Austria|India|Brazil|Israel|Taiwan|Singapore|Hong Kong|Mexico|Ireland|Greece|'
    r'Poland|Czech Republic|Czechia|Hungary|Russia|South Africa|Chile|Argentina|Saudi Arabia|Qatar|Iran|'
    r'Turkey|Thailand|Malaysia|Vietnam|Indonesia|Pakistan|Egypt)\.?$'
)


def _ends_address(part):
    return bool(re.search(r'\d', part)) or bool(_COUNTRY.match(part.strip()))


def _clean_name(text):
    text = re.sub(r'\s+', ' ', text).strip(' ,;.-')
    text = re.sub(r'^(and|the|The)\s+', '', text)
    # Drop an address run into the name ("Pharmacia Corporation 7000 Portage Road").
    words = text.split(' ')
    for index, word in enumerate(words):
        if index >= 2 and re.search(r'\d', word):
            text = ' '.join(words[:index])
            break
    return text.strip(' ,;.-')


def organisation_units(entry):
    """Cut one author's affiliation entry into organisation units."""
    units = []
    for chunk in _UNIT_SPLIT.split(entry or ''):
        if not chunk or not chunk.strip():
            continue
        parts = [part.strip() for part in chunk.split(',')]
        current = []
        for index, part in enumerate(parts):
            current.append(part)
            following = parts[index + 1] if index + 1 < len(parts) else ''
            if _ends_address(part) and following and not _ends_address(following):
                units.append(', '.join(current))
                current = []
        if current:
            units.append(', '.join(current))
    return [unit for unit in units if unit.strip()]


def _legal_form_name(unit):
    """The company named by a legal form in one unit, or ''."""
    if _FALSE_FORMS.search(unit) and not _LEGAL_FORM.search(_FALSE_FORMS.sub('', unit)):
        return ''
    parts = [part.strip() for part in unit.split(',')]
    for index, part in enumerate(parts):
        clean = _FALSE_FORMS.sub('', part)
        if not _LEGAL_FORM.search(clean):
            continue
        if _ONLY_LEGAL_FORM.match(part) or re.match(r'^(Inc|Ltd|LLC|Co)\b', part):
            if index == 0:
                continue
            before = parts[index - 1]
            if part.startswith('Co') and index + 1 < len(parts) and parts[index + 1].startswith('Ltd'):
                return _clean_name(f'{before}, Co., Ltd.')
            if re.search(r'\bCo\.?$', before) and part.startswith('Ltd'):
                return _clean_name(f'{before}, Ltd.')
            if _ADDRESS_PART.search(before):
                continue
            return _clean_name(f'{before} {part.split()[0]}')
        if re.search(r'\bCo\.?$', part) and index + 1 < len(parts) and parts[index + 1].startswith('Ltd'):
            return _clean_name(f'{part}, Ltd.')
        forms = {m.group(1) for m in _LEGAL_FORM.finditer(clean)}
        # "Co" alone (not "Co., Ltd") is too often a county; "AB" outside
        # Sweden is Alberta ("Calgary, AB").
        if not forms - {'Co'} or (not forms - {'Co', 'AB'} and 'Sweden' not in unit):
            continue
        return _clean_name(part)
    return ''


def classify_unit(unit):
    """(name, type, family) for one organisation unit, or None.

    Returns None for units that are not industry. ``family`` is None for
    companies found only by their legal form.
    """
    if not unit or NOT_INDUSTRY.search(unit):
        return None
    if _ANY_KNOWN.search(unit):
        for name, kind, family, pattern in KNOWN_ORGANISATIONS:
            if pattern.search(unit):
                return name, kind, family
    name = _legal_form_name(unit)
    if name and not NOT_INDUSTRY.search(name):
        return name, COMPANY, None
    return None


@lru_cache(maxsize=200000)
def entry_organisations(entry):
    """Industry organisations named in one author's affiliation entry, as (name, type, family) tuples."""
    hits = []
    for unit in organisation_units(entry):
        hit = classify_unit(unit)
        if hit and hit not in hits:
            hits.append(hit)
    return tuple(hits)


def _entries(affiliations):
    return [part.strip() for part in str(affiliations or '').split('|')]


def study_industry_affiliations(authors, affiliations):
    """Industry organisations among one study's author affiliations.

    ``authors`` is a list of author display names in order; ``affiliations``
    is the study's ``Affiliations`` text. Returns a dict:

    * ``organisations``: list of ``{name, type, family, authors}``, one per
      organisation, in order of first appearance. ``authors`` lists the
      authors whose entry names it, or is empty when ``per_author`` is False.
    * ``per_author``: False when every author carries the same combined
      affiliation text, so the organisation cannot be tied to an author.
    * ``authors_with_industry``: how many authors list an industry
      organisation (None when ``per_author`` is False).
    """
    entries = _entries(affiliations)
    non_empty = [entry for entry in entries if entry]
    per_author = not (len(non_empty) > 1 and len(set(non_empty)) == 1)
    found = OrderedDict()
    industry_authors = set()
    for index, entry in enumerate(entries):
        if not entry:
            continue
        for name, kind, family in entry_organisations(entry):
            item = found.setdefault(name, {'name': name, 'type': kind, 'family': family, 'authors': []})
            if per_author and index < len(authors):
                author = authors[index]
                if author and author not in item['authors']:
                    item['authors'].append(author)
                industry_authors.add(index)
            elif per_author:
                industry_authors.add(index)
    return {
        'organisations': list(found.values()),
        'per_author': per_author,
        'authors_with_industry': len(industry_authors) if per_author else None,
    }


def family_name(family):
    return FAMILY_NAMES.get(family or '', 'Other companies')
