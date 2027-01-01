"""Hand-checked funder merges: names that are the same organisation but that
spelling rules alone cannot match.

Each canonical name maps to the other names it absorbs. Names are matched
after spelling normalisation (see funder_aliases.name_key), so case, accents,
punctuation, a leading "The" and suffixes like "Inc." need not be listed.

Rules used to build this list (review 2026-12-22):
- Renamed organisations go under their current name (Statoil -> Equinor,
  Total -> TotalEnergies).
- A company's divisions, research arms, regional subsidiaries and programmes
  go under the parent company.
- Corporate foundations stay separate from their company: they are
  classified as industry-funded nonprofits, not companies.
- Joint ventures and separately listed companies stay separate (Dow Corning,
  Imperial Oil, Syncrude).
- Names that could be different organisations stay separate (a bare
  "Ministry of Environment", "Merck" vs "Merck KGaA").
"""

FUNDER_MERGES = {
    # --- Companies ---------------------------------------------------------
    'Exxon Mobil Corporation': (
        'ExxonMobil Research and Engineering Company',
        'ExxonMobil Upstream Research Company',
        'Exxon Upstream Research Company',
        'ExxonMobil research grant for Rutgers University',
    ),
    'Shell': ('Shell Canada', 'Shell United States', 'Shell Upstream America'),
    'BP': ('BP Global', 'BP International'),
    'TotalEnergies': (
        'Total',
        'Total E&P Canada',
        'Carbon Capture Utilization and Storage (CCUS) transverse Research and Development program from TotalEnergies S.E.',
    ),
    'Total Foundation': ('Total Corporate Foundation',),
    'Equinor': ('Statoil',),
    'DuPont': (
        'DuPont Corporate Remediation Group',
        'E. I. du Pont de Nemours and Company',
        'E.I. Dupont Canada Co.',
    ),
    'Samsung': ('Samsung Advanced Institute of Technology', 'Samsung PM2.5 SRP'),
    'Toyota Motor Corporation': ('Toyota Central Research and Development Laboratories Inc.',),
    'Tsinghua-Toyota Joint Research Institute': (
        'Tsinghua University-TOYOTA Research Center',
        'Tsinghua-Toyota General Research Center',
        'Tsinghua-Toyota Joint Research Fund',
        'Tsinghua-Toyota Joint Research Institute Inter-disciplinary Program',
        'Tsinghua-Toyota Joint Research Institute Inter-disciplinary project',
    ),
    'Syngenta': ('Syngenta International', 'Syngenta Crop Protection', 'Syngenta Canada'),
    'Unilever': (
        'Unilever UK Central Resources Limited',
        'Safety and Environmental Assurance Centre, Unilever',
    ),
    'Saudi Aramco': ('Aramco Services Company',),
    'Sinopec': ('SINOPEC Zhenhai Refining & Chemical Company', 'China Petrochemical Corporation'),
    # PetroChina is CNPC's listed subsidiary (CNPC holds over 80%), and
    # CNOOC Limited is CNOOC's: merged into the state-owned parents, unlike
    # other listed companies, so each group is one row (Dimitri, 2027-01-01).
    # PetroChina Innovation Foundation stays separate as a corporate foundation;
    # university alliances ("CNPC-SWPU Innovation Alliance") stay separate too.
    'China National Petroleum Corporation': (
        'CNPC', 'China National Petroleum Company', 'PetroChina', 'PetroChina Company Limited',
        'PetroChina Southwest Oil and Gas Field Company', 'PetroChina Southwest Oil and Gasfeild Company',
        'PetroChina Southwest Oil and Gasfield Company', 'PetroChina Southwest Oil & Gas field Company',
        'PetroChina Exploration & Production Company', 'PetroChina Technology Development',
        'PetroChina Changqing Oilfield Company', 'PetroChina Scientific Research and Technology Development Project',
        'Petrochemical Research Institute, China National Petroleum Corporation',
        'Research Institute of Petroleum Exploration and Development, China National Petroleum Corporation',
        'Research Institute of Petroleum Exploration and Development of China National Petroleum Company',
        'CNPC Innovation Fund', 'CNPC Innovation Found', 'CNPC Key Laboratory of Nano Chemistry',
        'CNPC Chuanqing Drilling Engineering Company Limited', 'Chuanqing Drilling Engineering Co., Ltd., CNPC',
        'the Major Technology Field Test Project of China National Petroleum Corporation',
        'the Major Scientific and Technological Project of China National Petroleum Corporation',
        'CNPC’s Key Applied Science and Technology Project',
    ),
    'China National Offshore Oil Corporation': (
        'CNOOC', 'CNOOC Limited', 'CNOOC Ltd.', 'CNOOC International', 'CNOOC Gas & Power Group Research & Development Center of China',
        'China National Offshore Oil Corporation Energy Development Co., Ltd.',
        'CNOOC Research Institute Co., Ltd., Science and Technology Projects',
        'The Science and Technology Project of CNOOC',
        'State Key Laboratory of Offshore Oil Exploitation, China National Offshore Oil Corporation Research Institute',
    ),
    # Renamed: GDF Suez became Engie in 2015; Val d'Orbieu-UCCOAR now trades as Vinadeis.
    'Engie': ('GDF Suez',),
    'Vinadeis': ('Val d’Orbieu-UCCOAR',),
    'General Electric': ('GE Oil and Gas',),
    'Microsoft': (
        'Microsoft Research Asia',
        'Microsoft Research Asia Collaborative Research Program',
        'Microsoft Climate Research Initiative program',
    ),
    'Google': ('Google Earth Engine',),
    'BHP': ('BHP Billiton', 'BHP Olympic Dam', 'BHP Billiton Marketing Asia PTE LTD.'),
    'Rio Tinto': ('Rio Tinto Group', 'Rio Tinto Alcan'),
    'Teck Resources Limited': ('Teck', 'Teck American Incorporated'),
    'Veolia': (
        'Veolia Water',
        'Veolia Water Technologies',
        'Veolia Environment (for project initiation)',
        'Veolia R&I',
    ),
    'EPCOR Utilities Inc.': ('EPCOR Water Services Inc.',),
    'Encana Corporation': ('Encana Services Company Ltd.',),
    'Eni': ('Eni Norge AS',),
    'CH2M HILL, Inc.': ('CH2M Canada Ltd.',),
    'BRL Groupe': (
        'BRL Group',
        "Compagnie d'aménagement du Bas-Rhône et du Languedoc (BRL)",
    ),
    'WSP': ('WSP Golder',),
    'Stantec': ('Stantec Consulting Ltd.',),
    'Spring Point Partners LLC': ('Spring Point LLC',),
    "L'Oréal": ("L'Oreal USA",),
    'Wessex Water': ('Wessex Water Services Ltd',),
    'Water Corporation of Western Australia': (
        'Water Corporation',  # all 7 studies have Australian authors
        'Western Australia Water Corporation',
    ),
    # --- Industry-funded nonprofits ----------------------------------------
    'European Chemical Industry Council': (
        'Cefic',
        'Cefic LRI',
        'Cefic Long-range Research Initiative',
        'THE EUROPEAN CHEMICAL INDUSTRY COUNCIL - Cefic- AISBL',
    ),
    'American Chemistry Council': (
        'American Chemistry Council’s Long-Range Research Initiative',
        'American Chemistry Council Toluene and Xylene Panel',
    ),
    'Gulf of Mexico Research Initiative': (
        'BP/Gulf of Mexico Research Initiative',
        'BP/the Gulf of Mexico Research Initiative',
    ),
    'Energy Biosciences Institute': ('Energy Biosciences Institute, University of California, Berkeley',),
    'Electric Power Research Institute': ('Electric Power Research Institute, Palo Alto, CA',),
    'Petroleum Technology Alliance Canada': ('Petroleum Technology Alliance of Canada (PTAC)',),
    'International Copper Association': ('Copper Alliance',),
    'Sumitomo Foundation': ('Sumitomo Fundation',),
    'Tencent Foundation': ('Tencent Foundation through the XPLORER PRIZE',),
    # --- Government, research councils and others ---------------------------
    'National Natural Science Foundation of China': (
        'National Nature Science Foundation of China',
        'National Natural Science Fund of China',
        'National Natural Science Foundations of China',
        'Natural Science Foundation of China',
        'National Science Foundation of China',
    ),
    'National Science Foundation': ('US National Science Foundation',),
    # A bare "Environmental Protection Agency" or "EPA" is resolved per study
    # (funder_aliases.resolve_us_epa); state agencies keep their own names.
    'U.S. Environmental Protection Agency': (
        'United States Environmental Protection Agency',
        'United States Environmental Protection Agency grant',
        'US EPA',
        'US Environmental Protection Agency (STAR Fellowship)',
        'U.S. EPA STAR Fellowship Program',
        'U.S. Environmental Protection Agency Science to Achieve Results (STAR) Program',
        'Environmental Protection Agency STAR',
        'Office of Research and Development, U.S. Environmental Protection Agency',
        'Office of Research and Development of the U.S. Environmental Protection Agency',
        'National Center for Environmental Research, U.S. Environmental Protection Agency',
        'Office of Water, U.S. Environmental Protection Agency',
    ),
    'U.S. Department of Energy': ('Department of Energy',),  # all bare uses have US authors
    'U.S. Bureau of Reclamation': ('Bureau of Reclamation',),
    'National Key Research and Development Program of China': (
        'National Key R&D Program of China',
        'National and Key R&D Program of China',
        'National Key R&D Program',
        'National Key Research and Development Program',
        'National Key Research and Development Project',
        'China National Key Research and Development Program',
    ),
    'China Postdoctoral Science Foundation': (
        'Chinese Postdoctoral Science Foundation',
        'Postdoctoral Science Foundation of China',
    ),
    'China Scholarship Council': ('Chinese Scholarship Council',),
    'Fundamental Research Funds for the Central Universities': (
        'Fundamental Research Funds for the Central Universities of China',
    ),
    'Youth Innovation Promotion Association of the Chinese Academy of Sciences': (
        'Youth Innovation Promotion Association, Chinese Academy of Sciences',
    ),
    'Research Grants Council, University Grants Committee': (
        'Research Grants Council, University Grants Committee, Hong Kong',
    ),
    'Swiss National Science Foundation': (
        'Schweizerischer Nationalfonds zur Förderung der Wissenschaftlichen Forschung',
        'Schweizerische Nationalfonds zur Förderung der Wissenschaftlichen Forschung',
    ),
    'Deutsche Forschungsgemeinschaft': (
        'German Research Foundation',
        'German Research Foundation (Deutsche Forschungsgemeinschaft, DFG)',
    ),
    'Engineering and Physical Sciences Research Council': (
        'UK Engineering and Physical Sciences Research Council (EPSRC)',
    ),
    'H2020 Marie Sklodowska-Curie Actions': ('H2020 Marie Skłodowska-Curie Actions',),
    'Natural Science Foundation of Jiangsu Province': (
        'Natural Science Foundation of Jiangsu Province, China',
        'Natural Science Fund of Jiangsu Province',
    ),
    'Natural Science Foundation of Zhejiang Province': (
        'Zhejiang Provincial Natural Science Foundation of China',
    ),
    'Natural Science Foundation of Beijing Municipality': ('Beijing Municipal Natural Science Foundation',),
    'Natural Science Foundation of Heilongjiang Province': (
        'Natural Science Foundation of Heilongjiang Province of China',
    ),
    'Natural Science Foundation of Guangdong Province': ('Provincial Natural Science Foundation of Guangdong',),
    'Guangdong Basic and Applied Basic Research Foundation': (
        'Guangdong Basic and Applied Basic Research Foundation, China',
    ),
    'Guangdong Foundation for Program of Science and Technology Research': (
        'Guangdong Foundation for the Program of Science and Technology Research',
    ),
    'Guangdong Science and Technology Department': ('Guangdong Science of Technology department',),
    'Guangdong Academy of Sciences': ('Guangdong Academy of Science',),
    'Priority Academic Program Development of Jiangsu Higher Education Institutions': (
        'Priority Academic Program Development of Jiangsu Higher Education Institute',
        'Priority Academic Program Development of the Jiangsu Higher Education Institutions',
    ),
    'Second Tibetan Plateau Scientific Expedition and Research Program': (
        'Second Tibetan Plateau Scientific Expedition and Research',
    ),
    'Ministerstvo Školství, Mládeže a Tělovýchovy': ('Ministerstva Školství, Mládeže A Telovýchovy',),
    'State Key Laboratory of Urban Water Resource and Environment, Harbin Institute of Technology': (
        'State Key Laboratory of Urban Water Resource and Environment',
        'State Key Laboratory of Urban Water Resources and Environment',
    ),
    'State Key Joint Laboratory of Environmental Simulation and Pollution Control': (
        'State Key Joint Laboratory of Environment Simulation and Pollution Control',
    ),
    'National Research Program for Key Issues in Air Pollution Control': (
        'National Research Program for Key Issue in Air Pollution Control',
        'National Research Program for Key Issues in Air Pollution Control of China',
        'National Research Program for Key Issues in Air Pollution Control, China',
    ),
    'National Engineering Laboratory for Mobile Source Emission Control Technology': (
        'National Engineering Lab for Mobile Source Emission Control Technology',
        'National Engineering Laboratory for Mobile Source Emission Control Technology of China',
    ),
    'Collaborative Innovation Center for Regional Environmental Quality': (
        'Collaborative Innovation Center of Regional Environmental Quality',
    ),
    'Science, Technology and Innovation Commission of Shenzhen Municipality': (
        'Shenzhen Science and Technology Innovation Commission',
        'Shenzhen Science, Technology and Innovation Commission',
        'Shenzhen Science and Technology Innovation Committee',
        'Science Technology and Innovation Commission of Shenzhen',
        'Science Technology and Innovation Committee of Shenzhen Municipality',
    ),
    'Beijing Municipal Commission of Education': ('Beijing Municipal Education Commission',),
    'Tianjin Municipal Science and Technology Commission': ('Tianjin Municipal Science and Technology Committee',),
    'Science and Technology Department of Zhejiang Province': (
        'Department of Science and Technology of Zhejiang Province',
    ),
    'Key Research and Development Program of Zhejiang Province': (
        'Key Research and Development Program of Zhejiang Province, China',
    ),
    'National Science Fund for Distinguished Young Scholars': (
        'China National Science Fund for Distinguished Young Scholars',
    ),
    'National Social Science Fund of China': ('National Social Science Fund',),
    'Sanming Project of Medicine in Shenzhen': ('Sanming Project of Medicine in Shenzhen of China',),
    'K. C. Wong Education Foundation': ('K. C. Wong Education Foundation of China',),
    'China Association for Science and Technology': ('China Association of Science and Technology',),
    'Southern Marine Science and Engineering Guangdong Laboratory (Zhuhai)': (
        'Southern Marine Science and Engineering Guangdong Laboratory (Zhuhai), China',
    ),
    'Lawrence Berkeley National Laboratory': ('Lawrence Berkely National Laboratory',),
    'Alberta Innovates - Energy and Environment Solutions': (
        'Alberta Innovates - Energy and Environment Solution',
    ),
    'Wellcome Trust': ('Wellcome Trust, UK',),
    'Qatar National Research Fund': ('Qatar National Research Foundation',),
    'Alliance of International Science Organizations': ('Alliance of International Science Organization',),
    'Northern Contaminants Program': ('Northern Contaminant Program', 'Northern Contaiminants Program'),
    'Consortium for Clean Coal Utilization, Washington University in St. Louis': (
        'Consortium for Clean Coal Utilization, Washington University',
        'Consortium for Clean Coal Utilization, Washington UIniversity',
    ),
    'Petroleum Technology Development Fund': ('Petroleum Technology Development Fund, Nigeria',),
}
