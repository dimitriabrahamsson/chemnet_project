"""Search terms that name a class of chemicals rather than one compound.

PubChem resolves a class name such as "siloxane" to a single record (for
siloxane, one small ring), so a search used to show that one structure and
only the studies that wrote the class name. A class search now covers the
class: the studies that name it and the studies that name any of its members
found in the data (D4, D5 and D6 for siloxanes), and the chemical page lists
those members instead of one structure.

Each class lists the names people search for (``terms``), a short neutral
description, and a pattern that recognises its members by name. Members are
the chemicals in the data whose lower-case name matches ``members``; names in
``terms`` themselves are not counted as members.
"""
import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ChemicalClass:
    key: str
    label: str
    description: str
    terms: frozenset
    members: re.Pattern
    exclude: re.Pattern = field(default=re.compile(r'(?!x)x'))
    # Well-known members, shown as examples whether or not they appear in the data.
    examples: tuple = ()


def _terms(text):
    return frozenset(item.strip() for item in text.split('|') if item.strip())


def _any(*patterns):
    return re.compile('|'.join(f'(?:{pattern})' for pattern in patterns))


CHEMICAL_CLASSES = [
    ChemicalClass(
        key='siloxanes',
        label='Siloxanes',
        description=(
            'Siloxanes are compounds with a backbone of alternating silicon and oxygen atoms '
            '(Si-O-Si) and organic groups, usually methyl groups, on the silicon. They are the building '
            'blocks of silicones. Cyclic volatile methylsiloxanes such as D4, D5 and D6 are used in '
            'shampoos, deodorants and other personal care products and as intermediates for silicone '
            'polymers such as polydimethylsiloxane (PDMS). Because they are volatile and persistent, '
            'D4, D5 and D6 are studied as environmental contaminants, and the EU restricts them in '
            'wash-off cosmetics.'
        ),
        examples=(
            'Octamethylcyclotetrasiloxane (D4)',
            'Decamethylcyclopentasiloxane (D5)',
            'Dodecamethylcyclohexasiloxane (D6)',
            'Hexamethyldisiloxane (L2)',
            'Polydimethylsiloxane (PDMS)',
        ),
        terms=_terms(
            'siloxane|siloxanes|methylsiloxane|methylsiloxanes|cyclic siloxanes|'
            'cyclic volatile methylsiloxanes|volatile methylsiloxanes|cvms|vms|'
            'cyclosiloxanes|linear siloxanes|silicones|silicone'
        ),
        members=_any(r'siloxan', r'^d[3-6]$', r'^l[2-6]$', r'^pdms$', r'^cvmss?$', r'^silicone oil$'),
    ),
    ChemicalClass(
        key='pfas',
        label='Per- and polyfluoroalkyl substances (PFAS)',
        description=(
            'PFAS are thousands of synthetic organic chemicals in which carbon atoms carry fluorine '
            'instead of hydrogen. The carbon-fluorine bond is among the strongest in chemistry, which '
            'makes PFAS resistant to heat, water and grease, and also makes them very persistent, '
            "hence the nickname 'forever chemicals'. They are used in non-stick cookware, stain- and "
            'water-repellent textiles, food packaging and firefighting foams. PFOA and PFOS, the best '
            'studied, are listed under the Stockholm Convention, and the US EPA set national drinking '
            'water limits for PFAS in 2024.'
        ),
        examples=(
            'PFOA (perfluorooctanoic acid)',
            'PFOS (perfluorooctanesulfonic acid)',
            'PFHxS (perfluorohexanesulfonic acid)',
            'PFNA (perfluorononanoic acid)',
            'GenX (HFPO-DA)',
        ),
        terms=_terms(
            'pfas|pfass|per- and polyfluoroalkyl substances|perfluoroalkyl substances|'
            'polyfluoroalkyl substances|polyfluoroalkyl|perfluoroalkyl|'
            'perfluorinated compounds|pfcs|pfc|perfluoroalkyl acids|pfaas|pfaa|'
            'fluorinated compounds'
        ),
        members=_any(r'perfluoro', r'polyfluoro', r'fluorotelomer', r'^pf[a-z]{2,5}s?$',
                     r'^\d:\d ?ftoh', r'^\d:\d ?fts', r'^genx$', r'^hfpo-da$', r'^adona$', r'^f-53b$',
                     r'^fto?hs?$'),
        exclude=re.compile(r'^pfs$'),
    ),
    ChemicalClass(
        key='pahs',
        label='Polycyclic aromatic hydrocarbons (PAHs)',
        description=(
            'Polycyclic aromatic hydrocarbons (PAHs) are organic compounds made only of carbon and '
            'hydrogen, arranged in two or more fused benzene rings. They form when coal, oil, gas, '
            'wood, tobacco or food are burned incompletely, and they occur naturally in crude oil and '
            'coal tar. People are exposed through air pollution, smoke and grilled or smoked food. '
            'Several PAHs, most notably benzo[a]pyrene, are carcinogenic, and the US EPA lists 16 '
            'PAHs as priority pollutants.'
        ),
        examples=(
            'Naphthalene',
            'Phenanthrene',
            'Pyrene',
            'Fluoranthene',
            'Benzo[a]pyrene',
            'Chrysene',
        ),
        terms=_terms(
            'pah|pahs|polycyclic aromatic hydrocarbon|polycyclic aromatic hydrocarbons|'
            'polyaromatic hydrocarbons|polynuclear aromatic hydrocarbons|oxy-pahs|'
            'nitro-pahs|alkylated pahs'
        ),
        members=_any(r'naphthalene$', r'anthracene', r'phenanthrene', r'pyrene', r'fluoranthene',
                     r'chrysene', r'acenaphth', r'fluorene$', r'perylene', r'coronene', r'retene',
                     r'triphenylene', r'^bap$', r'^b\[a\]p$'),
    ),
    ChemicalClass(
        key='pcbs',
        label='Polychlorinated biphenyls (PCBs)',
        description=(
            'Polychlorinated biphenyls (PCBs) are a family of 209 compounds (congeners) in which one '
            'to ten chlorine atoms are attached to a biphenyl molecule. They were made from the 1920s '
            'to the 1970s, often sold as mixtures such as Aroclor, and used in transformers, '
            'capacitors, sealants and paints. Production was banned in the US in 1979 and worldwide '
            'under the Stockholm Convention, but PCBs persist and build up in food webs.'
        ),
        examples=(
            'PCB-153',
            'PCB-118',
            'PCB-138',
            'PCB-180',
            'Aroclor 1254',
        ),
        terms=_terms(
            'pcb|pcbs|polychlorinated biphenyl|polychlorinated biphenyls|aroclor|aroclors'
        ),
        members=_any(r'^pcb[- ]?\d+', r'^aroclor ?\d+', r'chlorobiphenyl', r'^oh-pcbs?', r'^ho-pcbs?',
                     r'^meso2-pcbs?'),
    ),
    ChemicalClass(
        key='pbdes',
        label='Polybrominated diphenyl ethers (PBDEs)',
        description=(
            'Polybrominated diphenyl ethers (PBDEs) are brominated flame retardants added to '
            'plastics, furniture foam, electronics and textiles. Commercial mixtures (penta-, octa- '
            'and deca-BDE) have been phased out and listed under the Stockholm Convention because '
            'they are persistent, accumulate in people and wildlife and may affect neurodevelopment.'
        ),
        examples=(
            'BDE-47',
            'BDE-99',
            'BDE-153',
            'BDE-209',
        ),
        terms=_terms('pbde|pbdes|polybrominated diphenyl ether|polybrominated diphenyl ethers'),
        members=_any(r'^(?:[a-z]+-)?bdes?-?\d+', r'bromodiphenyl ether', r'^deca-bde$', r'^penta-bde$',
                     r'^octa-bde$', r'^oh-bdes?', r'^meo-bdes?'),
    ),
    ChemicalClass(
        key='dioxins',
        label='Dioxins and furans',
        description=(
            'Dioxins and furans (polychlorinated dibenzo-p-dioxins and dibenzofurans, PCDD/Fs) are '
            'unwanted by-products of combustion, such as waste incineration, and of some chemical '
            'manufacturing and paper bleaching. They are persistent, build up in fatty food, and the '
            'most toxic, 2,3,7,8-TCDD, is classed as a human carcinogen. Toxicity of mixtures is '
            'usually reported as toxic equivalents (TEQ).'
        ),
        examples=(
            '2,3,7,8-TCDD',
            '1,2,3,7,8-PeCDD',
            '2,3,7,8-TCDF',
            'OCDD',
        ),
        terms=_terms(
            'dioxin|dioxins|pcdd|pcdds|pcdf|pcdfs|pcdd/fs|pcdd/f|dioxins and furans|'
            'polychlorinated dibenzo-p-dioxins|polychlorinated dibenzofurans|'
            'polychlorinated dibenzo-p-dioxins and dibenzofurans'
        ),
        members=_any(r'dibenzo-p-dioxin', r'dibenzofuran', r'^tcdd$', r'^ocdd$', r'^ocdf$',
                     r'^\d,\d,\d,\d-tcd[df]$', r'^pbdds?$', r'^pbdfs?$'),
    ),
    ChemicalClass(
        key='phthalates',
        label='Phthalates',
        description=(
            'Phthalates are esters of phthalic acid, used mainly as plasticizers to make PVC soft and '
            'flexible, and also in cosmetics, fragrances and coatings. They are not bound to the '
            'plastic and leach out, so exposure is widespread and is usually measured through their '
            'metabolites in urine. Several, including DEHP, DBP and BBP, are restricted in toys and '
            'other products because of effects on male reproductive development.'
        ),
        examples=(
            'Di(2-ethylhexyl) phthalate (DEHP)',
            'Dibutyl phthalate (DBP)',
            'Benzyl butyl phthalate (BBP)',
            'Diethyl phthalate (DEP)',
            'Diisononyl phthalate (DINP)',
        ),
        terms=_terms('phthalate|phthalates|phthalate esters|phthalic acid esters|paes|pae'),
        members=_any(r'phthalate', r'^dehp$', r'^dnbp$', r'^dibp$', r'^bbp$', r'^bbzp$', r'^dinp$',
                     r'^didp$', r'^dep$', r'^dmp$', r'^dnop$', r'^mehp$', r'^mbp$', r'^mbzp$'),
        # Polyethylene terephthalate is a plastic, not a phthalate plasticizer.
        exclude=re.compile(r'poly|^terephthalate$|^\(?pet\)?$'),
    ),
    ChemicalClass(
        key='bisphenols',
        label='Bisphenols',
        description=(
            'Bisphenols are compounds with two phenol rings joined by a bridging group. Bisphenol A '
            '(BPA) is used to make polycarbonate plastics and epoxy resins that line food cans. '
            'Because BPA can act like the hormone estrogen, it has been restricted in baby bottles '
            'and food contact materials, and substitutes such as bisphenol S and F are now common and '
            'studied for similar effects.'
        ),
        examples=(
            'Bisphenol A (BPA)',
            'Bisphenol S (BPS)',
            'Bisphenol F (BPF)',
            'Bisphenol AF (BPAF)',
            'Tetrabromobisphenol A (TBBPA)',
        ),
        terms=_terms('bisphenol|bisphenols|bisphenol analogues|bisphenol analogs'),
        members=_any(r'^bisphenol [a-z]+$', r'^bp[a-z]{1,2}$', r'tetrabromobisphenol', r'^tbbpa$'),
        exclude=re.compile(r'^bpde$'),  # benzo[a]pyrene diol epoxide
    ),
    ChemicalClass(
        key='parabens',
        label='Parabens',
        description=(
            'Parabens are esters of 4-hydroxybenzoic acid used as preservatives in cosmetics, '
            'personal care products, medicines and foods. They are absorbed through the skin and '
            "found in most people's urine. Some have weak estrogen-like activity, and the EU has "
            'banned several longer-chain parabens in cosmetics.'
        ),
        examples=(
            'Methylparaben',
            'Ethylparaben',
            'Propylparaben',
            'Butylparaben',
        ),
        terms=_terms('paraben|parabens'),
        members=_any(r'paraben$', r'hydroxybenzoate$'),
    ),
    ChemicalClass(
        key='opes',
        label='Organophosphate esters (OPEs)',
        description=(
            'Organophosphate esters (OPEs) are phosphoric acid esters used as flame retardants and '
            'plasticizers in furniture foam, electronics and building materials. Use grew as PBDEs '
            'were phased out. Several chlorinated OPEs, such as TCEP and TDCIPP, are of concern for '
            'carcinogenicity and other health effects.'
        ),
        examples=(
            'Tris(2-chloroethyl) phosphate (TCEP)',
            'Tris(1-chloro-2-propyl) phosphate (TCIPP)',
            'Tris(1,3-dichloro-2-propyl) phosphate (TDCIPP)',
            'Triphenyl phosphate (TPHP)',
        ),
        terms=_terms(
            'ope|opes|opfr|opfrs|organophosphate ester|organophosphate esters|'
            'organophosphate flame retardants|organophosphorus flame retardants'
        ),
        members=_any(r'^tri[a-z()\- ,0-9]*phosphate$', r'^tphp$', r'^tpp$', r'^tcep$', r'^tcpp$',
                     r'^tdcpp$', r'^tdcipp$', r'^tbep$', r'^tnbp$', r'^ehdpp$', r'^dphp$'),
        exclude=re.compile(r'polyphosphate'),
    ),
    ChemicalClass(
        key='neonicotinoids',
        label='Neonicotinoids',
        description=(
            "Neonicotinoids are insecticides chemically related to nicotine that act on insects' "
            'nervous systems. They are systemic, so they spread through the whole plant, and are '
            'widely used as seed coatings. Concern about harm to bees and other pollinators led the '
            'EU to ban outdoor use of imidacloprid, clothianidin and thiamethoxam in 2018.'
        ),
        examples=(
            'Imidacloprid',
            'Clothianidin',
            'Thiamethoxam',
            'Acetamiprid',
            'Thiacloprid',
        ),
        terms=_terms('neonicotinoid|neonicotinoids|neonics'),
        members=_any(r'^(?:imidacloprid|clothianidin|thiamethoxam|acetamiprid|thiacloprid|'
                     r'dinotefuran|nitenpyram)$', r'imidacloprid'),
    ),
    ChemicalClass(
        key='pyrethroids',
        label='Pyrethroids',
        description=(
            'Pyrethroids are synthetic insecticides modelled on the natural pyrethrins of '
            'chrysanthemum flowers. They are used in agriculture, household insect sprays, mosquito '
            'control and treated clothing. They are highly toxic to fish and aquatic invertebrates, '
            'and exposure in people is measured through urinary metabolites.'
        ),
        examples=(
            'Permethrin',
            'Cypermethrin',
            'Deltamethrin',
            'Bifenthrin',
            'Lambda-cyhalothrin',
        ),
        terms=_terms('pyrethroid|pyrethroids|synthetic pyrethroids'),
        members=_any(r'^(?:permethrin|cypermethrin|alpha-cypermethrin|deltamethrin|bifenthrin|'
                     r'cyfluthrin|beta-cyfluthrin|esfenvalerate|fenvalerate|lambda-cyhalothrin|'
                     r'λ-cyhalothrin|cyhalothrin|tefluthrin|fenpropathrin|tetramethrin|allethrin|'
                     r'phenothrin|resmethrin|prallethrin|etofenprox|flumethrin|transfluthrin)$'),
    ),
    ChemicalClass(
        key='chlorinated_paraffins',
        label='Chlorinated paraffins',
        description=(
            'Chlorinated paraffins are complex mixtures of chlorinated straight-chain alkanes used as '
            'plasticizers, flame retardants and metalworking fluids. They are grouped by chain length '
            'into short-chain (SCCPs), medium-chain (MCCPs) and long-chain (LCCPs) mixtures. SCCPs '
            '(2017) and MCCPs (2025) are listed under the Stockholm Convention.'
        ),
        examples=(
            'Short-chain chlorinated paraffins (SCCPs)',
            'Medium-chain chlorinated paraffins (MCCPs)',
            'Long-chain chlorinated paraffins (LCCPs)',
        ),
        terms=_terms('chlorinated paraffin|chlorinated paraffins|cps|chlorinated alkanes'),
        members=_any(r'^[sml]ccps?$', r'chain chlorinated paraffin', r'^vsccps?$'),
    ),
    ChemicalClass(
        key='thms',
        label='Trihalomethanes (THMs)',
        description=(
            'Trihalomethanes (THMs) are disinfection byproducts that form when chlorine used to treat '
            'drinking water reacts with natural organic matter. The four regulated THMs are '
            'chloroform, bromodichloromethane, dibromochloromethane and bromoform, and the US limits '
            'their total in drinking water to 80 micrograms per litre.'
        ),
        examples=(
            'Chloroform',
            'Bromodichloromethane',
            'Dibromochloromethane',
            'Bromoform',
        ),
        terms=_terms('trihalomethane|trihalomethanes|thm|thms'),
        members=_any(r'^(?:chloroform|bromoform|bromodichloromethane|dibromochloromethane|'
                     r'chlorodibromomethane|iodoform|tcm|tbm|bdcm|dbcm)$', r'iodo-?thms?'),
    ),
    ChemicalClass(
        key='haas',
        label='Haloacetic acids (HAAs)',
        description=(
            'Haloacetic acids (HAAs) are disinfection byproducts that form when chlorine reacts with '
            'organic matter in water. Five of them (HAA5) are regulated in US drinking water, with a '
            'combined limit of 60 micrograms per litre.'
        ),
        examples=(
            'Monochloroacetic acid',
            'Dichloroacetic acid',
            'Trichloroacetic acid',
            'Monobromoacetic acid',
            'Dibromoacetic acid',
        ),
        terms=_terms('haloacetic acid|haloacetic acids|haa|haas|haa5|haa9'),
        members=_any(r'^(?:mono|di|tri)?(?:chloro|bromo|iodo|bromochloro|bromodichloro|'
                     r'dibromochloro)+acetic acid$', r'^[mdt][cbi]aa$'),
    ),
    ChemicalClass(
        key='nitrosamines',
        label='Nitrosamines',
        description=(
            'Nitrosamines are N-nitroso compounds, many of which are probable human carcinogens. They '
            'form in cured meats, tobacco smoke and some industrial processes, and as disinfection '
            'byproducts when water is treated with chloramine. NDMA is the best known and has been '
            'found as an impurity in several medicines.'
        ),
        examples=(
            'N-Nitrosodimethylamine (NDMA)',
            'N-Nitrosodiethylamine (NDEA)',
            'N-Nitrosopyrrolidine (NPYR)',
            'N-Nitrosomorpholine (NMOR)',
        ),
        terms=_terms('nitrosamine|nitrosamines|n-nitrosamines|n-nitrosamine'),
        members=_any(r'^n-nitroso', r'^ndma$', r'^ndea$', r'^npyr$', r'^npip$', r'^nmor$',
                     r'^ndpa$', r'^ndba$'),
    ),
]

_BY_TERM = {term: cls for cls in CHEMICAL_CLASSES for term in cls.terms}
_BY_LABEL = {cls.label.casefold(): cls for cls in CHEMICAL_CLASSES}
# Labels the site used before (links and bookmarks still send them).
_BY_LABEL.update({
    label.casefold(): next(cls for cls in CHEMICAL_CLASSES if cls.key == key)
    for label, key in (
        ('PFAS (per- and polyfluoroalkyl substances)', 'pfas'),
        ('PAHs (polycyclic aromatic hydrocarbons)', 'pahs'),
        ('PCBs (polychlorinated biphenyls)', 'pcbs'),
        ('PBDEs (polybrominated diphenyl ethers)', 'pbdes'),
        ('Organophosphate esters', 'opes'),
        ('Trihalomethanes', 'thms'),
        ('Haloacetic acids', 'haas'),
    )
})


def _normalize(name):
    return re.sub(r'\s+', ' ', str(name or '')).strip().lower()


def class_for_term(name):
    """The ChemicalClass a search term names, or None for a single compound."""
    return _BY_TERM.get(_normalize(name))


def is_member(cls, name):
    """True when the chemical ``name`` belongs to ``cls`` (class names excluded)."""
    lowered = _normalize(name)
    if not lowered or lowered in cls.terms or lowered in _BY_TERM:
        return False
    if cls.exclude.search(lowered):
        return False
    return bool(cls.members.search(lowered))


def class_names(cls, all_names):
    """Names in ``all_names`` that name ``cls`` itself or one of its members."""
    return [
        name for name in all_names
        if _normalize(name) in cls.terms or is_member(cls, name)
    ]


def class_for_label_or_term(name):
    """The class whose display label or search term is ``name`` (as the
    class search returns its label, follow-up requests may send either)."""
    if not isinstance(name, str):
        return None
    return _BY_LABEL.get(name.strip().casefold()) or class_for_term(name)
