from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from pathlib import Path
from collections import Counter
from .serializers import (
    ChemicalSearchSerializer,
    CompanySearchSerializer, 
    UniversitySearchSerializer,
    ResearcherSearchSerializer
)
from .network_functions import (
    chemical_class_members,
    chemical_class_rows,
    chemical_graph_suffix,
    show_chem_class_connections,
    show_chem_class_network,
    get_researcher_matches,
    get_university_profile,
    show_chemical_network,
    show_company_network_pyvis,
    show_uni_network_pyvis,
    show_researcher_network_pyvis_from_row,
    comparing_researchers,
    ALL_RESEARCHER_SPELLINGS,
    combine_researcher_rows,
    researcher_graph_filename,
    researcher_match_summaries,
    researcher_study_rows,
    show_chem_connections,
    show_company_connections,
    show_uni_connections,
    show_res_connections,
    chem_per_row,
    no_dup_comp,
    comparing_unis,
    get_top_chemicals_for_company,
    load_funding_source_table_for_category,
    get_funding_source_row,
    parse_chemicals_list,
    obtain_inchikey_from_pubchem,
    get_company_funding_rows,
    get_university_rows,
    get_chemical_row,
    get_pubchem_image_url,
    resolve_pubchem_alias_to_known_chemical,
    company_classification_dict,
    company_classification_records,
    main,
    get_category_color,
    get_category_display_name,
    funder_category,
    get_researcher_by_person,
    get_researcher_rows,
    get_study_index,
)
from .utils.researcher_names import as_stored_order
from .utils.search_helpers import (
    build_normalized_lookup,
    resolve_case_insensitive_name,
    get_close_matches_custom,
)
from .utils.company_classifications import get_company_classification_details, get_relationship_key
from .utils.funder_profiles import get_funder_profile
from .utils.chemical_classes import CHEMICAL_CLASSES, class_for_label_or_term, class_for_term
from .utils.chemical_profiles import chemical_profile
from .utils.chemical_synonyms import canonical_key as canonical_chemical_key, canonical_name as canonical_chemical_name
from .utils.chemical_groups import GROUP_OPTIONS as CHEMICAL_GROUP_OPTIONS
from .utils.chemical_groups import chemical_groups as chemical_group_names
from .utils.chemical_matching import chemical_display_name, normalize_chemical_name
import random
import re
import pandas as pd


ALL_CHEMICAL_NAMES = sorted({name for names in chem_per_row['chemical'] for name in names})
ALL_CHEMICAL_NAME_LOOKUP = build_normalized_lookup(ALL_CHEMICAL_NAMES)
# The same names as papers spell them, for autocomplete ("CO2", not "co2").
# Searches still resolve through ALL_CHEMICAL_NAMES, ignoring case.
ALL_CHEMICAL_DISPLAY_NAMES = sorted({chemical_display_name(name) for name in ALL_CHEMICAL_NAMES}, key=str.lower)
# Search examples: organic chemicals that industry funders (companies and
# industry-funded nonprofits) study most often in the data, kept only if the
# data has them.
CHEMICAL_EXAMPLE_CANDIDATES = [
    'Benzene', 'Toluene', 'Trichloroethene', 'PFOA', 'Polychlorinated biphenyls',
    'Polycyclic aromatic hydrocarbons', 'Naphthenic acids', 'Dichloromethane', 'Methane',
]
CHEMICAL_EXAMPLES = [name for name in CHEMICAL_EXAMPLE_CANDIDATES if name.lower() in ALL_CHEMICAL_NAME_LOOKUP]
ALL_COMPANY_NAMES = sorted(set(no_dup_comp))
ALL_COMPANY_NAME_LOOKUP = build_normalized_lookup(ALL_COMPANY_NAMES)
ALL_UNIVERSITY_NAMES = sorted(comparing_unis['University'].dropna().unique())
ALL_UNIVERSITY_NAME_LOOKUP = build_normalized_lookup(ALL_UNIVERSITY_NAMES)
ALL_RESEARCHER_NAMES = ALL_RESEARCHER_SPELLINGS
ALL_RESEARCHER_NAME_LOOKUP = build_normalized_lookup(ALL_RESEARCHER_NAMES)
from .utils.funding_stats import CATEGORY_ORDER, FUNDING_PLACEHOLDERS, compute_funding_stats
from .utils.funder_search import count_funder_studies, resolve_funder_name, suggest_funders

FUNDER_STUDY_COUNTS = count_funder_studies(main['Funding Sources'], FUNDING_PLACEHOLDERS)
# Funder examples, kept only if they are names the data actually has.
FUNDER_EXAMPLE_CANDIDATES = [
    'National Natural Science Foundation of China', 'Dow Chemical Company', 'BASF', 'Exxon Mobil Corporation',
    'Shell', 'Chevron', 'American Chemistry Council', 'U.S. Department of Energy',
    'U.S. Department of Agriculture', 'U.S. Department of Defense', 'Agilent Foundation',
    'Gulf of Mexico Research Initiative', 'Health Effects Institute', 'DuPont',
]
FUNDER_EXAMPLES = [
    name for name in (resolve_funder_name(c, ALL_COMPANY_NAME_LOOKUP) for c in FUNDER_EXAMPLE_CANDIDATES)
    if name in FUNDER_STUDY_COUNTS
]

_FUNDING_STATS = None


def build_funding_stats_cache():
    """Funding stats for the loaded data, computed once and then reused.

    The data and classifications only change when the server reloads, so
    there is no need to recount every mention on each chart request.
    """
    global _FUNDING_STATS
    if _FUNDING_STATS is None:
        _FUNDING_STATS = compute_funding_stats(main['Funding Sources'].fillna(''), company_classification_dict)
    category_totals, source_counts_by_category, _ = _FUNDING_STATS
    return category_totals, source_counts_by_category


def funding_stats_summary():
    build_funding_stats_cache()
    return _FUNDING_STATS[2]


def _pubchem_alias_fallback(query, valid_names):
    """Try resolving a query to a known dataset chemical via PubChem aliases."""
    if query is None:
        return {
            'matched_name': None,
            'inchikey': None,
            'aliases': [],
        }
    return resolve_pubchem_alias_to_known_chemical(query, valid_names)


def wants_name_lists(request):
    """False for ?names=0: the search pages only need the examples, and the
    full name lists are megabytes (19 MB for universities)."""
    return str(request.query_params.get('names', '1')).strip().lower() not in {'0', 'false', 'no'}


def get_request_mode(request):
    mode = request.query_params.get('mode', 'full')
    return mode if mode in {'full', 'connections', 'graph'} else 'full'


def get_connection_threshold(request):
    raw_value = request.query_params.get('connection_threshold')
    if raw_value is not None:
        try:
            threshold = int(raw_value)
        except (TypeError, ValueError):
            threshold = 0
    else:
        legacy_value = str(request.query_params.get('drop_singletons', '')).strip().lower()
        threshold = 1 if legacy_value in {'1', 'true', 'yes', 'y'} else 0

    return threshold if threshold in {0, 1, 2, 3} else 0


def load_graph_html(iframe_url):
    if not iframe_url:
        return None
    filename = iframe_url.rsplit('/', 1)[-1]
    graph_path = Path(__file__).resolve().parent.parent / 'staticfiles' / filename
    if not graph_path.is_file():
        return None
    try:
        return graph_path.read_text(encoding='utf-8')
    except Exception:
        return None

def _chemical_profile_payload(chemical, inchikey):
    """Facts panel and our own summary for one chemical (no Wikipedia)."""
    return chemical_profile(
        chemical_display_name(chemical),
        inchikey if inchikey and inchikey != 'Error' else None,
    )


def _chemical_class_payload(cls, mode, connection_threshold):
    payload = {
        'success': True,
        'chemical': cls.label,
        'chemical_groups': sorted(chemical_group_names(cls.label)),
        'inchikey': None,
        'chemical_class': {
            'key': cls.key,
            'label': cls.label,
            'member_count': len(chemical_class_members(cls)),
            'examples': list(cls.examples),
        },
    }
    if mode != 'graph':
        payload.update({
            'connections': show_chem_class_connections(cls),
            'description': cls.description,
            'description_source': 'Chemical Funding Atlas',
            'image_url': None,
        })
    if mode != 'connections':
        iframe_url = show_chem_class_network(cls, max_connection_count=connection_threshold)
        payload['iframe_url'] = iframe_url
        payload['graph_html'] = load_graph_html(iframe_url) if (mode == 'graph' and iframe_url) else None
    return payload


class ChemicalSearchAPI(APIView):
    def get(self, request):
        # Return example chemicals and all chemical names for autocomplete
        example_chemicals = [{'name': name, 'inchikey': ''} for name in CHEMICAL_EXAMPLES]
        random_examples = random.sample(example_chemicals, min(3, len(example_chemicals)))
        
        return Response({
            'example_chemicals': random_examples,
            **({'all_chemical_names': ALL_CHEMICAL_DISPLAY_NAMES} if wants_name_lists(request) else {}),
        })
    
    def post(self, request):
        serializer = ChemicalSearchSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        mode = get_request_mode(request)
        connection_threshold = get_connection_threshold(request)
        
        data = serializer.validated_data
        chemical = data.get('chemical', '').strip()
        inchikey = data.get('inchikey', '').strip().upper()
        # "MeHg" -> "methylmercury", "PCB" -> "pcbs": the merged name the
        # data uses (utils/chemical_synonyms.py).
        if chemical and not class_for_label_or_term(chemical):
            chemical = canonical_chemical_name(normalize_chemical_name(chemical))
        if inchikey:
            inchikey = canonical_chemical_key(inchikey)
        all_chemical_names = ALL_CHEMICAL_NAMES
        if chemical:
            chemical = resolve_case_insensitive_name(
                chemical,
                all_chemical_names,
                normalized_lookup=ALL_CHEMICAL_NAME_LOOKUP,
            )
        chemical_inputted = bool(chemical)

        # A class name ("siloxanes", "PFAS") covers every member of the class
        # instead of the one structure PubChem gives that name.
        chemical_class = class_for_label_or_term(data.get('chemical', '')) if not inchikey else None
        if chemical_class:
            return Response(_chemical_class_payload(chemical_class, mode, connection_threshold))

        if inchikey and not chemical:
            chemical_inputted = False
            row = chem_per_row[chem_per_row['inchikey'] == inchikey]
            if not row.empty and isinstance(row.iloc[0]['chemical'], list) and row.iloc[0]['chemical']:
                chemical = row.iloc[0]['chemical'][0]
            elif not row.empty and row.iloc[0]['chemical']:
                # defensive fallback if parsing changed
                chem_value = row.iloc[0]['chemical']
                chemical = chem_value[0] if isinstance(chem_value, list) and chem_value else str(chem_value)
            else:
                chemical = "inchikey_search"
        if not chemical and not inchikey:
            return Response({'error': 'Either chemical name or inchikey is required'}, 
                          status=status.HTTP_400_BAD_REQUEST)

        if mode == 'connections':
            if inchikey:
                connections = show_chem_connections(inchikey=inchikey)
                profile = _chemical_profile_payload(chemical, inchikey)
                description = profile['summary']
                description_source = 'Chemical Funding Atlas' if description else None
            else:
                row = get_chemical_row(chemical=chemical)
                if row is None or row.empty:
                    # Mirror graph behavior: try resolving a PubChem InChIKey when
                    # name lookup in chem_per_row does not match (e.g., Gold vs Au).
                    if chemical:
                        fallback_inchikey = obtain_inchikey_from_pubchem(chemical)
                        if fallback_inchikey:
                            inchikey = fallback_inchikey
                            row = get_chemical_row(chemical=chemical, inchikey=inchikey)

                if row is None or row.empty:
                    suggestions = get_close_matches_custom(
                        chemical or inchikey,
                        all_chemical_names,
                        normalized_lookup=ALL_CHEMICAL_NAME_LOOKUP,
                    )
                    pubchem_aliases = []
                    if not suggestions and chemical:
                        alias_result = _pubchem_alias_fallback(chemical, all_chemical_names)
                        pubchem_aliases = alias_result.get('aliases') or []
                        matched_name = alias_result.get('matched_name')
                        matched_inchikey = alias_result.get('inchikey')
                        if matched_name:
                            chemical = matched_name
                            if matched_inchikey:
                                inchikey = matched_inchikey
                            row = get_chemical_row(chemical=chemical, inchikey=inchikey)
                            if row is None or row.empty:
                                row = get_chemical_row(chemical=chemical)
                            if row is None or row.empty:
                                row = get_chemical_row(inchikey=inchikey) if inchikey else row

                    if row is not None and not row.empty:
                        # Continue normal connection flow below using resolved chemical.
                        pass
                    else:
                        if not suggestions and pubchem_aliases:
                            suggestions = pubchem_aliases[:5]
                        message = f"Chemical '{chemical or inchikey}' not found"
                        if pubchem_aliases:
                            message += ". PubChem aliases/proxy names found."
                        return Response({
                            'success': False,
                            'chemical': chemical,
                            'inchikey': inchikey,
                            'suggestions': suggestions,
                            'pubchem_aliases': pubchem_aliases,
                            'message': message,
                        })

                # Prefer inchikey-based connections when available so aliases map
                # to the same connection set as the symbol/name present in dataset.
                row_inchikey = row.iloc[0]['inchikey'] if not row.empty and 'inchikey' in row.columns else None
                if row_inchikey and row_inchikey != 'Error':
                    connections = show_chem_connections(inchikey=row_inchikey, row=row)
                    inchikey = row_inchikey
                else:
                    connections = show_chem_connections(chemical, row=row)

                profile = _chemical_profile_payload(chemical, inchikey)
                description = profile['summary']
                description_source = 'Chemical Funding Atlas' if description else None

            if not connections:
                suggestions = get_close_matches_custom(
                    chemical or inchikey,
                    all_chemical_names,
                    normalized_lookup=ALL_CHEMICAL_NAME_LOOKUP,
                )
                return Response({
                    'success': False,
                    'chemical': chemical,
                    'inchikey': inchikey,
                    'suggestions': suggestions,
                    'message': f"Chemical '{chemical or inchikey}' not found"
                })

            return Response({
                'success': True,
                'chemical': chemical_display_name(chemical),
                'chemical_groups': sorted(chemical_group_names(chemical_display_name(chemical))),
                'inchikey': inchikey,
                'connections': connections,
                'profile': profile,
                'description': description,
                'description_source': description_source,
            })

        # Process search
        if inchikey:
            found = show_chemical_network(chemical, inch=inchikey, max_connection_count=connection_threshold)
            connections = show_chem_connections(inchikey=inchikey)
        elif chemical:
            found = show_chemical_network(chemical, inch='Error', max_connection_count=connection_threshold)
            connections = show_chem_connections(chemical)
        
        if found:
            singleton_suffix = ''
            if connection_threshold == 1:
                singleton_suffix = '_no_singletons'
            elif connection_threshold > 1:
                singleton_suffix = f'_le{connection_threshold}'
            if chemical and inchikey and inchikey != 'Error':
                safe_chemical = chemical.replace(' ', '_').replace('/', '_').replace('\\', '_').replace('.', '_')
                safe_inch = inchikey.replace('/', '_').replace('\\', '_').replace('-', '_')
                iframe_url = f"/networks/network_{safe_chemical}_{safe_inch}{singleton_suffix}.html"
            else:
                safe_chemical = chemical.replace(' ', '_').replace('/', '_').replace('\\', '_').replace('.', '_')
                iframe_url = f"/networks/network_{safe_chemical}_no_inchikey{singleton_suffix}.html"
            
            # Get PubChem description
            profile = _chemical_profile_payload(chemical, inchikey)
            description = profile['summary']
            description_source = 'Chemical Funding Atlas' if description else None
            
            payload = {
                'success': True,
                'chemical': chemical_display_name(chemical),
                'chemical_groups': sorted(chemical_group_names(chemical_display_name(chemical))),
                'inchikey': inchikey,
                'iframe_url': iframe_url,
                'graph_html': load_graph_html(iframe_url) if mode == 'graph' else None,
                'connections': connections,
                'description': description,
                'description_source': description_source,
                'profile': profile,
            }
            if mode == 'graph':
                payload.pop('connections', None)
                payload.pop('description', None)
                payload.pop('description_source', None)
                payload.pop('profile', None)
            return Response(payload)
        else:
            if chemical and chemical_inputted:
                inchikey = obtain_inchikey_from_pubchem(chemical)
                if inchikey:
                    found = show_chemical_network(chemical, inch=inchikey, max_connection_count=connection_threshold)
                    connections = show_chem_connections(inchikey=inchikey)
                if found:
                    singleton_suffix = ''
                    if connection_threshold == 1:
                        singleton_suffix = '_no_singletons'
                    elif connection_threshold > 1:
                        singleton_suffix = f'_le{connection_threshold}'
                    if chemical and inchikey and inchikey != 'Error':
                        safe_chemical = chemical.replace(' ', '_').replace('/', '_').replace('\\', '_').replace('.', '_')
                        safe_inch = inchikey.replace('/', '_').replace('\\', '_').replace('-', '_')
                        iframe_url = f"/networks/network_{safe_chemical}_{safe_inch}{singleton_suffix}.html"
                    profile = _chemical_profile_payload(chemical, inchikey)
                    description = profile['summary']
                    description_source = 'Chemical Funding Atlas' if description else None

                    payload = {
                        'success': True,
                        'chemical': chemical_display_name(chemical),
                        'chemical_groups': sorted(chemical_group_names(chemical_display_name(chemical))),
                        'inchikey': inchikey,
                        'iframe_url': iframe_url,
                        'graph_html': load_graph_html(iframe_url) if mode == 'graph' else None,
                        'connections': connections,
                        'description': description,
                        'description_source': description_source,
                        'profile': profile,
                    }
                    if mode == 'graph':
                        payload.pop('connections', None)
                        payload.pop('description', None)
                        payload.pop('description_source', None)
                        payload.pop('profile', None)
                    return Response(payload)
                else:
                    suggestions = get_close_matches_custom(
                        chemical or inchikey,
                        all_chemical_names,
                        normalized_lookup=ALL_CHEMICAL_NAME_LOOKUP,
                    )
                    pubchem_aliases = []
                    if not suggestions and chemical:
                        alias_result = _pubchem_alias_fallback(chemical, all_chemical_names)
                        pubchem_aliases = alias_result.get('aliases') or []
                        matched_name = alias_result.get('matched_name')
                        matched_inchikey = alias_result.get('inchikey')
                        if matched_name:
                            chemical = matched_name
                            inchikey = matched_inchikey or inchikey
                            found = show_chemical_network(chemical, inch=inchikey or 'Error', max_connection_count=connection_threshold)
                            connections = show_chem_connections(inchikey=inchikey) if inchikey else show_chem_connections(chemical)
                            if found:
                                singleton_suffix = ''
                                if connection_threshold == 1:
                                    singleton_suffix = '_no_singletons'
                                elif connection_threshold > 1:
                                    singleton_suffix = f'_le{connection_threshold}'
                                if chemical and inchikey and inchikey != 'Error':
                                    safe_chemical = chemical.replace(' ', '_').replace('/', '_').replace('\\', '_').replace('.', '_')
                                    safe_inch = inchikey.replace('/', '_').replace('\\', '_').replace('-', '_')
                                    iframe_url = f"/networks/network_{safe_chemical}_{safe_inch}{singleton_suffix}.html"
                                else:
                                    safe_chemical = chemical.replace(' ', '_').replace('/', '_').replace('\\', '_').replace('.', '_')
                                    iframe_url = f"/networks/network_{safe_chemical}_no_inchikey{singleton_suffix}.html"

                                profile = _chemical_profile_payload(chemical, inchikey)
                                description = profile['summary']
                                description_source = 'Chemical Funding Atlas' if description else None

                                payload = {
                                    'success': True,
                                    'chemical': chemical_display_name(chemical),
                                    'chemical_groups': sorted(chemical_group_names(chemical_display_name(chemical))),
                                    'inchikey': inchikey,
                                    'iframe_url': iframe_url,
                                    'graph_html': load_graph_html(iframe_url) if mode == 'graph' else None,
                                    'connections': connections,
                                    'description': description,
                                    'description_source': description_source,
                                    'profile': profile,
                                }
                                if mode == 'graph':
                                    payload.pop('connections', None)
                                    payload.pop('description', None)
                                    payload.pop('description_source', None)
                                    payload.pop('profile', None)
                                return Response(payload)

                    if not suggestions and pubchem_aliases:
                        suggestions = pubchem_aliases[:5]
            else:
                suggestions = get_close_matches_custom(
                    chemical or inchikey,
                    all_chemical_names,
                    normalized_lookup=ALL_CHEMICAL_NAME_LOOKUP,
                )
                pubchem_aliases = []
                if not suggestions and chemical:
                    alias_result = _pubchem_alias_fallback(chemical, all_chemical_names)
                    pubchem_aliases = alias_result.get('aliases') or []
                    if not suggestions and pubchem_aliases:
                        suggestions = pubchem_aliases[:5]
    
            message = f"Chemical '{chemical or inchikey}' not found"
            if 'pubchem_aliases' not in locals():
                pubchem_aliases = []
            if pubchem_aliases:
                message += ". PubChem aliases/proxy names found."
            return Response({
                'success': False,
                'chemical': chemical,
                'inchikey': inchikey,
                'suggestions': suggestions,
                'pubchem_aliases': pubchem_aliases,
                'message': message,
            })

class CompanySearchAPI(APIView):
    def get(self, request):
        all_company_names = ALL_COMPANY_NAMES
        example_companies = FUNDER_EXAMPLES
        random_examples = random.sample(example_companies, min(3, len(example_companies)))
        
        return Response({
            'example_companies': random_examples,
            **({'all_company_names': all_company_names} if wants_name_lists(request) else {}),
            'category_options': ['Affiliations', 'Chemicals', 'Researchers', 'Universities'],
            'chemical_group_options': CHEMICAL_GROUP_OPTIONS
        })
    
    def post(self, request):
        serializer = CompanySearchSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        mode = get_request_mode(request)
        connection_threshold = get_connection_threshold(request)
        
        data = serializer.validated_data
        company = resolve_funder_name(data['company'], ALL_COMPANY_NAME_LOOKUP)
        category = data['category']
        chemical_group = data['chemical_group']
        sep_country = data['sep_country']
        company_funding_rows = get_company_funding_rows(company)

        if mode == 'connections':
            if company_funding_rows is None or company_funding_rows.empty:
                return Response({
                    'success': False,
                    'company': company,
                    'suggestions': suggest_funders(company, ALL_COMPANY_NAME_LOOKUP, FUNDER_STUDY_COUNTS),
                    'message': f"Funder '{company}' not found"
                })

            connections = show_company_connections(company, company_funding_rows=company_funding_rows, chemical_group=chemical_group)
            description = None  # no Wikipedia on funder pages; the profile carries our own summary
            return Response({
                'success': True,
                'company': company,
                'connections': connections,
                'description': description,
                'profile': get_funder_profile(company),
                'classification': get_company_classification_details(company, company_classification_records),
                'relationship_key': get_relationship_key(),
            })
        
        found = show_company_network_pyvis(company, category=category, 
                                         chemical_group=chemical_group, 
                                         sep_country=sep_country,
                                         company_funding_rows=company_funding_rows,
                                         max_connection_count=connection_threshold)
        
        if found:
            singleton_suffix = ''
            if connection_threshold == 1:
                singleton_suffix = '_no_singletons'
            elif connection_threshold > 1:
                singleton_suffix = f'_le{connection_threshold}'
            safe_company = company.replace(' ', '_').replace('/', '_').replace('\\', '_').replace('.', '_')
            safe_category = category.replace(' ', '_')
            
            if category == 'Chemicals':
                iframe_url = f"/networks/network_{safe_company}_{safe_category}_{chemical_graph_suffix(chemical_group)}{singleton_suffix}.html"
            elif category == 'Affiliations':
                if sep_country:
                    iframe_url = f"/networks/network_{safe_company}_{safe_category}_by_country{singleton_suffix}.html"
                else:
                    iframe_url = f"/networks/network_{safe_company}_{safe_category}_combined{singleton_suffix}.html"
            else:
                iframe_url = f"/networks/network_{safe_company}_{safe_category}{singleton_suffix}.html"
            
            connections = show_company_connections(company, company_funding_rows=company_funding_rows, chemical_group=chemical_group)
            
            description = None  # no Wikipedia on funder pages; the profile carries our own summary

            payload = {
                'success': True,
                'company': company,
                'iframe_url': iframe_url,
                'graph_html': load_graph_html(iframe_url) if mode == 'graph' else None,
                'connections': connections,
                'description': description,
                'profile': get_funder_profile(company),
                'classification': get_company_classification_details(company, company_classification_records),
                'relationship_key': get_relationship_key(),
            }
            if mode == 'graph':
                payload.pop('connections', None)
                payload.pop('description', None)
                payload.pop('profile', None)
                payload.pop('classification', None)
                payload.pop('relationship_key', None)
            return Response(payload)
        else:
            return Response({
                'success': False,
                'company': company,
                'suggestions': suggest_funders(company, ALL_COMPANY_NAME_LOOKUP, FUNDER_STUDY_COUNTS),
                'message': f"Funder '{company}' not found"
            })

class UniversitySearchAPI(APIView):
    def get(self, request):
        all_university_names = ALL_UNIVERSITY_NAMES
        example_universities = [
            "Harvard University",
            "Stanford University", 
            "Massachusetts Institute of Technology",
            "University of Cambridge",
            "University of Oxford",
            "California Institute of Technology",
            "Princeton University",
            "Yale University",
            "University of Chicago",
            "Columbia University",
            "New York University"
        ]
        example_universities = [
            name for name in example_universities if not get_university_profile(name).empty
        ] or ALL_UNIVERSITY_NAMES[:3]
        random_examples = random.sample(example_universities, min(3, len(example_universities)))
        
        return Response({
            'example_universities': random_examples,
            **({'all_university_names': all_university_names} if wants_name_lists(request) else {}),
            'category_options': ['Chemicals', 'Funding Sources'],
            'chemical_group_options': CHEMICAL_GROUP_OPTIONS
        })
    
    def post(self, request):
        serializer = UniversitySearchSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        mode = get_request_mode(request)
        connection_threshold = get_connection_threshold(request)
        
        data = serializer.validated_data
        all_university_names = ALL_UNIVERSITY_NAMES
        university = resolve_case_insensitive_name(
            data['university'],
            all_university_names,
            normalized_lookup=ALL_UNIVERSITY_NAME_LOOKUP,
        )
        category = data['category']
        chemical_group = data['chemical_group']
        uni_rows = get_university_rows(university)

        if mode == 'connections':
            if uni_rows is None or uni_rows.empty:
                suggestions = get_close_matches_custom(
                    university,
                    all_university_names,
                    normalized_lookup=ALL_UNIVERSITY_NAME_LOOKUP,
                )
                return Response({
                    'success': False,
                    'university': university,
                    'suggestions': suggestions,
                    'message': f"University '{university}' not found"
                })

            connections = show_uni_connections(university, uni_rows=uni_rows, chemical_group=chemical_group)
            return Response({
                'success': True,
                'university': university,
                'connections': connections,
            })
        
        found = show_uni_network_pyvis(university, category=category, 
                                     chemical_group=chemical_group,
                                     uni_rows=uni_rows,
                                     max_connection_count=connection_threshold)
        
        if found:
            singleton_suffix = ''
            if connection_threshold == 1:
                singleton_suffix = '_no_singletons'
            elif connection_threshold > 1:
                singleton_suffix = f'_le{connection_threshold}'
            safe_uni = university.replace(' ', '_').replace('/', '_').replace('\\', '_').replace('.', '_')
            safe_category = category.replace(' ', '_')
            
            if category == 'Chemicals':
                iframe_url = f"/networks/network_{safe_uni}_{safe_category}_{chemical_graph_suffix(chemical_group)}{singleton_suffix}.html"
            else:
                iframe_url = f"/networks/network_{safe_uni}_{safe_category}{singleton_suffix}.html"
            
            connections = show_uni_connections(university, uni_rows=uni_rows, chemical_group=chemical_group)

            payload = {
                'success': True,
                'university': university,
                'iframe_url': iframe_url,
                'graph_html': load_graph_html(iframe_url) if mode == 'graph' else None,
                'connections': connections
            }
            if mode == 'graph':
                payload.pop('connections', None)
            return Response(payload)
        else:
            suggestions = get_close_matches_custom(
                university,
                all_university_names,
                normalized_lookup=ALL_UNIVERSITY_NAME_LOOKUP,
            )
            
            return Response({
                'success': False,
                'university': university,
                'suggestions': suggestions,
                'message': f"University '{university}' not found"
            })

class ResearcherSearchAPI(APIView):
    def get(self, request):
        all_researcher_names = ALL_RESEARCHER_NAMES
        example_researchers = [
            'Abrahamsson, Dimitri',
            'Jiang, Guibin',
            'Yang, Xin',
            'Xie, Hongyu',
            'Nikiforov, Vladimir A.',
            'Lynch, Iseult',
            'Pan, Wenxiao',
            'Restituito, Sophie',
            'Kyrtopoulos, Soterios A.',
            'Wei, Jing'
        ]
        random_examples = random.sample(example_researchers, 3)
        
        return Response({
            'example_researchers': random_examples,
            **({'all_researcher_names': all_researcher_names} if wants_name_lists(request) else {}),
        })
    
    def post(self, request):
        serializer = ResearcherSearchSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        data = serializer.validated_data
        researcher = data['researcher'].strip()
        selected_index = data.get('selected_index')
        combine = data.get('combine', False)
        category = data.get('category', 'Funding Sources')
        
        # Find all matches: one row per person who goes by this name.
        typed = researcher
        person = data.get('person')
        if person is not None:
            all_matches = get_researcher_by_person(person)
        else:
            all_matches = get_researcher_matches(researcher)
        # Row of comparing_researchers for each match: the "person" that /api/explore/ takes.
        persons = [int(p) for p in comparing_researchers.index.get_indexer(all_matches.index)]
        all_matches = all_matches.reset_index(drop=True)
        matches = researcher_match_summaries(all_matches)
        for match, position in zip(matches, persons):
            match['person'] = position

        if not matches:
            # Names are stored "Last, First"; also try the typed name that way round.
            suggestions = get_close_matches_custom(
                as_stored_order(researcher),
                ALL_RESEARCHER_NAMES,
                normalized_lookup=ALL_RESEARCHER_NAME_LOOKUP,
            ) or get_close_matches_custom(
                researcher,
                ALL_RESEARCHER_NAMES,
                normalized_lookup=ALL_RESEARCHER_NAME_LOOKUP,
            )
            
            return Response({
                'success': False,
                'researcher': researcher,
                'suggestions': suggestions,
                'message': f"Researcher '{researcher}' not found"
            })

        researcher = all_matches.iloc[0]['Researcher']

        row = None
        chosen = all_matches
        if len(matches) == 1:
            row = all_matches.iloc[0].to_dict()
        elif combine:
            row = combine_researcher_rows(all_matches, researcher)
        elif selected_index is not None and 0 <= int(selected_index) < len(matches):
            chosen = all_matches.iloc[[int(selected_index)]]
            row = chosen.iloc[0].to_dict()
            researcher = row['Researcher']

        if row is not None:
            researcher_rows = researcher_study_rows(row)
            found = show_researcher_network_pyvis_from_row(row, category=category, researcher_rows=researcher_rows)
            if found:
                iframe_url = f"/networks/{researcher_graph_filename(row, category)}"
                connections = show_res_connections(
                    researcher, matches=chosen, researcher_rows=researcher_rows, category=category,
                )
                return Response({
                    'success': True,
                    'researcher': researcher,
                    'iframe_url': iframe_url,
                    'graph_html': load_graph_html(iframe_url),
                    'connections': connections,
                    'matches': matches,
                    'profile': matches[0] if len(matches) == 1 else (
                        None if combine else matches[int(selected_index)]
                    ),
                })

        # Several people share this name and none is chosen yet: list them.
        return Response({
            'success': False,
            'researcher': researcher,
            'matches': matches,
            'needs_selection': True,
            'category': category,
            'message': f"{len(matches)} researchers match '{typed}'. Pick one or combine them."
        })

class FundingTableAPI(APIView):
    def get(self, request):
        company_name = request.GET.get('company_name')
        category = (request.GET.get('category') or 'all').strip().lower()
        try:
            top_n = int(request.GET.get('top_n', 50))
        except (TypeError, ValueError):
            top_n = 50
        top_n = max(1, top_n)

        allowed_categories = {'all', 'government', 'university', 'foundation', 'company', 'industry nonprofit', 'unknown'}
        if category not in allowed_categories:
            category = 'all'

        all_table_df = load_funding_source_table_for_category('all', top_n=1000000)

        if company_name:
            known_names = all_table_df['company'].dropna().astype(str).tolist()
            company_name = resolve_case_insensitive_name(
                resolve_funder_name(company_name, ALL_COMPANY_NAME_LOOKUP), known_names)
        if company_name:
            try:
                row_data = get_funding_source_row(company_name)
                if row_data:
                    # Parse chemicals with counts from semicolon-separated string
                    top_chemicals = parse_chemicals_list(row_data.get('top_chemicals', ''))[:5]

                    # No Wikipedia text on funder pages; the profile carries our own summary.
                    description = None

                    return Response({
                        'success': True,
                        'company_name': company_name,
                        'top_chemicals': top_chemicals,
                        'description': description,
                        'profile': get_funder_profile(company_name),
                    })

                top_chemicals = get_top_chemicals_for_company(company_name, limit=5)
                description = None  # no Wikipedia on funder pages
                
                return Response({
                    'success': True,
                    'company_name': company_name,
                    'top_chemicals': top_chemicals,
                    'description': description,
                    'profile': get_funder_profile(company_name),
                })
            except Exception as e:
                return Response({
                    'success': False,
                    'error': str(e)
                }, status=500)
        else:
            try:
                rows = load_funding_source_table_for_category(category, top_n=top_n)

                funding_data = []
                for _, row in rows.iterrows():
                    count_value = row.get('study_count', row.get('count', 0))
                    funding_data.append({
                        'company': row.get('company', ''),
                        'count': int(count_value) if count_value is not None else 0,
                        'classification': row.get('classification', 'Unknown')
                    })
                
                return Response({
                    'success': True,
                    'funding_data': funding_data,
                    'total_companies': len(funding_data),
                    'category': category,
                    'top_n': top_n,
                })
            except Exception as e:
                return Response({
                    'success': False,
                    'error': str(e)
                }, status=500)


class FundingSourceStatsAPI(APIView):
    """Top-level category statistics for the funding dashboard chart."""

    def get(self, request):
        try:
            if 'Funding Sources' not in main.columns:
                return Response({
                    'success': False,
                    'error': 'Funding Sources column not found in data'
                }, status=400)

            category_stats, _ = build_funding_stats_cache()

            data = [
                {
                    'name': cat,
                    'value': count,
                    'color': get_category_color(cat),
                    'displayName': get_category_display_name(cat)
                }
                for cat, count in sorted(category_stats.items(), key=lambda x: x[1], reverse=True)
                if count > 0
            ]

            return Response({
                'success': True,
                'mode': 'categories',
                'data': data,
                'categoriesData': data,
                'overallTotal': sum(category_stats.values()),
                'total': sum(category_stats.values()),
                **funding_stats_summary(),
            })
        except Exception as e:
            return Response({
                'success': False,
                'error': str(e)
            }, status=500)


class FundingSourceHierarchyAPI(APIView):
    """Hierarchical category → source drill-down data for the funding dashboard."""

    def get(self, request):
        try:
            category = request.GET.get('category', '').strip().lower()
            top_n = int(request.GET.get('top_n', 20))
            top_n = max(1, min(top_n, 100))

            if 'Funding Sources' not in main.columns:
                return Response({
                    'success': False,
                    'error': 'Funding Sources column not found in data'
                }, status=400)

            category_stats, source_counts_by_category = build_funding_stats_cache()

            category_title = category.title() if category else ''

            if category_title and category_title in category_stats:
                sorted_sources = source_counts_by_category.get(category_title, Counter()).most_common(top_n)
                drilldown_data = [
                    {
                        'name': source,
                        'value': count,
                        'category': category_title,
                        'color': get_category_color(category_title),
                        'displayName': source[:40] + '...' if len(source) > 40 else source
                    }
                    for source, count in sorted_sources
                ]

                return Response({
                    'success': True,
                    'mode': 'drilldown',
                    'category': category_title,
                    'categoryDisplay': get_category_display_name(category_title),
                    'drilldownData': drilldown_data,
                    'categoryTotal': category_stats.get(category_title, 0),
                    'overallTotal': sum(category_stats.values())
                })

            categories_data = [
                {
                    'name': cat,
                    'value': count,
                    'color': get_category_color(cat),
                    'displayName': get_category_display_name(cat)
                }
                for cat, count in sorted(category_stats.items(), key=lambda x: x[1], reverse=True)
                if count > 0
            ]

            return Response({
                'success': True,
                'mode': 'categories',
                'categoriesData': categories_data,
                'data': categories_data,
                'overallTotal': sum(category_stats.values()),
                'total': sum(category_stats.values()),
                **funding_stats_summary(),
            })

        except Exception as e:
            return Response({
                'success': False,
                'error': str(e)
            }, status=500)


class FundingSourceStudiesAPI(APIView):
    """Study list for a specific funding source in the dashboard drill-down."""

    def get(self, request):
        try:
            source = (request.GET.get('source') or '').strip()
            if not source:
                return Response({
                    'success': False,
                    'error': 'source query parameter is required',
                }, status=400)

            try:
                limit = int(request.GET.get('limit', 100))
            except (TypeError, ValueError):
                limit = 100
            limit = max(1, min(limit, 500))

            if 'Funding Sources' not in main.columns:
                return Response({
                    'success': False,
                    'error': 'Funding Sources column not found in data'
                }, status=400)

            source_lower = source.lower()
            studies = []
            seen = set()

            for _, row in main.iterrows():
                funding_sources_cell = row.get('Funding Sources')
                if pd.isna(funding_sources_cell):
                    continue

                sources = [item.strip() for item in str(funding_sources_cell).split(';') if item.strip()]
                if not any(item.lower() == source_lower for item in sources):
                    continue

                title_raw = row.get('Title')
                doi_raw = row.get('DOI')
                url_raw = row.get('URL')
                year_raw = row.get('Year')

                title = str(title_raw).strip() if pd.notna(title_raw) else ''
                doi = str(doi_raw).strip() if pd.notna(doi_raw) else ''
                url = str(url_raw).strip() if pd.notna(url_raw) else ''

                year = None
                if pd.notna(year_raw):
                    try:
                        year = int(float(year_raw))
                    except (TypeError, ValueError):
                        year = None

                dedupe_key = doi or f"{title}|{year}|{url}"
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)

                journal_raw = row.get('Journal')
                studies.append({
                    'title': title or 'Untitled Study',
                    'doi': doi or None,
                    'url': url or None,
                    'year': year,
                    'journal': str(journal_raw).strip() if pd.notna(journal_raw) and str(journal_raw).strip() else None,
                })

            studies.sort(key=lambda item: (item['year'] is None, -(item['year'] or 0), item['title']))
            limited_studies = studies[:limit]

            return Response({
                'success': True,
                'source': source,
                'studyCount': len(studies),
                'returnedCount': len(limited_studies),
                'studies': limited_studies,
            })
        except Exception as e:
            return Response({
                'success': False,
                'error': str(e)
            }, status=500)



class DataInfoAPI(APIView):
    """Which data and code this server is running, for citing and comparing results."""

    _cached = None

    def get(self, request):
        from django.conf import settings
        from .utils.data_info import DATA_SOURCES, code_version, file_fingerprint, pipeline_version, journal_coverage

        if DataInfoAPI._cached is None:
            years = pd.to_numeric(main['Year'], errors='coerce').dropna() if 'Year' in main.columns else pd.Series(dtype=float)
            classification_counts = Counter(company_classification_dict.values())
            category_totals, _ = build_funding_stats_cache()
            DataInfoAPI._cached = {
                'success': True,
                'code_commit': code_version(settings.BASE_DIR),
                'pipeline': pipeline_version(),
                'studies': {
                    'rows': int(len(main)),
                    'unique_dois': int(main['DOI'].nunique()) if 'DOI' in main.columns else None,
                    'first_year': int(years.min()) if not years.empty else None,
                    'last_year': int(years.max()) if not years.empty else None,
                },
                'journals': journal_coverage(main),
                'funding_mentions_by_category': {category: int(category_totals[category]) for category in CATEGORY_ORDER},
                'classifications': {
                    'file_fingerprint': file_fingerprint(Path(settings.BASE_DIR) / 'data' / 'company_classifications.json'),
                    'sources': int(len(company_classification_dict)),
                    'by_category': {category: int(classification_counts.get(category, 0)) for category in CATEGORY_ORDER},
                },
                'data_sources': DATA_SOURCES,
            }
        return Response(DataInfoAPI._cached)


class FundingInsightsAPI(APIView):
    """Industry share by year, chemical classes by funder type and the top
    industry funders, for the charts on the Data Charts page."""

    _cached = None

    def get(self, request):
        from .network_functions import get_study_index, industry_ties
        from .utils.funding_insights import compute_country_ties, compute_funding_insights

        if FundingInsightsAPI._cached is None:
            def column(name):
                return main[name] if name in main.columns else pd.Series([''] * len(main))
            FundingInsightsAPI._cached = compute_funding_insights(
                column('Funding Sources').fillna(''),
                column('Year'),
                column('Chemicals Mentioned').fillna(''),
                company_classification_dict,
                tie_groups=industry_ties.groups,
            )
            FundingInsightsAPI._cached['countryTies'] = compute_country_ties(
                get_study_index().countries, industry_ties.groups,
            )
        return Response({'success': True, **FundingInsightsAPI._cached})


class FunderFamiliesAPI(APIView):
    """Funders grouped into families, for the periodic table of funders.

    Without parameters: every family with the members its tiles show.
    With ?family=<id>: that family with all its members.
    """

    _cached = None

    def get(self, request):
        from .utils.funder_families import FAMILY_IDS, build_funder_families

        if FunderFamiliesAPI._cached is None:
            table = load_funding_source_table_for_category('all', top_n=None)
            FunderFamiliesAPI._cached = (len(table), build_funder_families(
                zip(table['company'], table['study_count'], table['classification'])
            ))
        total_funders, families = FunderFamiliesAPI._cached

        family_id = (request.GET.get('family') or '').strip()
        if family_id:
            if family_id not in FAMILY_IDS:
                return Response({'success': False, 'error': 'Unknown family'}, status=404)
            family = next(item for item in families if item['id'] == family_id)
            return Response({'success': True, 'family': family})

        shown = [{**family, 'members': family['members'][:family['size']]} for family in families]
        return Response({
            'success': True,
            'families': shown,
            # Ranks count every funder, including the few not yet classified.
            'total_funders': total_funders,
        })


class IndustryTiesAPI(APIView):
    """Industry funding and industry-affiliated authors.

    Without parameters: the whole dataset, by year, with the organisations
    that appear most often among author affiliations.
    With ?kind=chemical|funder|university|researcher&name=... (and
    &inchikey=... for chemicals): the studies behind that search result. For
    a funder that is also an organisation authors list (Dow, ExxonMobil),
    ``affiliated_authors`` adds the studies with authors from it.
    """

    _overview = None
    KINDS = ('chemical', 'funder', 'university', 'researcher')

    def get(self, request):
        from .network_functions import industry_ties, get_researcher_rows
        from .utils.chemical_matching import chemical_rows

        kind = (request.GET.get('kind') or '').strip().lower()
        name = (request.GET.get('name') or '').strip()
        inchikey = (request.GET.get('inchikey') or '').strip()

        if not kind:
            if IndustryTiesAPI._overview is None:
                summary = industry_ties.summary(range(len(main)), study_limit=0, organisation_limit=40)
                summary.pop('authored_studies')
                IndustryTiesAPI._overview = {
                    'success': True,
                    **summary,
                    'by_year': industry_ties.by_year(),
                }
            return Response(IndustryTiesAPI._overview)

        if kind not in self.KINDS:
            return Response({'success': False, 'error': f'kind must be one of {", ".join(self.KINDS)}'}, status=400)
        if not name and not (kind == 'chemical' and inchikey):
            return Response({'success': False, 'error': 'name is required'}, status=400)

        if kind == 'chemical':
            key = inchikey if inchikey and inchikey not in ('Error', 'Not Found') else name
            chemical_class = None if inchikey else class_for_label_or_term(name)
            rows = chemical_class_rows(chemical_class) if chemical_class else chemical_rows(main, key)
        elif kind == 'funder':
            rows = get_company_funding_rows(name)
        elif kind == 'university':
            rows = get_university_rows(name)
        elif _int_param(request, 'person') is not None:
            # One person picked among same-named researchers.
            rows, _, _ = _entity_rows('researcher', name, person=_int_param(request, 'person'))
            if rows is None:
                rows = main.iloc[0:0]
        else:
            # Names are stored "Last, First"; the researcher search returns them that way.
            rows = get_researcher_rows(name)
            if rows.empty and ',' not in name:
                rows = get_researcher_rows(as_stored_order(name))

        positions = [position for position in main.index.get_indexer(rows.index) if position >= 0]
        payload = {'success': True, 'kind': kind, 'name': name, **industry_ties.summary(positions)}
        if kind == 'funder':
            organisation = industry_ties.organisation_for_funder(name)
            payload['affiliated_authors'] = (
                industry_ties.organisation_authors(organisation, positions) if organisation else None
            )
        return Response(payload)


# -- Search pages: typed suggestions and the charted view (utils/explore.py) ----

EXPLORE_VIEWS = {
    'funder': ('chemicals', 'institutions', 'researchers', 'countries'),
    'chemical': ('funders', 'institutions', 'researchers'),
    'university': ('funders', 'chemicals', 'researchers'),
    'researcher': ('funders', 'coauthors', 'chemicals'),
}


def _int_param(request, name):
    try:
        return int(request.GET.get(name))
    except (TypeError, ValueError):
        return None


def _entity_rows(kind, name, inchikey='', person=None):
    """(rows of main, shown name, names to leave out of the view) for one search, or (None, name, ())."""
    from .utils.chemical_matching import chemical_rows
    from .utils.funder_search import resolve_funder_name

    if kind == 'chemical':
        chemical_class = None if inchikey else class_for_label_or_term(name)
        if chemical_class:
            return chemical_class_rows(chemical_class), chemical_class.label, ()
        key = inchikey if inchikey and inchikey not in ('Error', 'Not Found') else name
        # Shown as the site names it everywhere: "PFOA" -> "Perfluorooctanoic acid (PFOA)".
        shown = chemical_display_name(canonical_chemical_name(normalize_chemical_name(name))) if name else name
        return chemical_rows(main, key), shown, ()
    if kind == 'funder':
        funder = resolve_funder_name(name, ALL_COMPANY_NAME_LOOKUP)
        return get_company_funding_rows(funder), funder, (funder,)
    if kind == 'university':
        return get_university_rows(name), name, ()
    if person is not None:
        matches = get_researcher_by_person(person)
        if matches.empty:
            return None, name, ()
        row = matches.iloc[0]
        positions = sorted(set(row['Papers'] or []))
        return main.iloc[positions], row['Researcher'], tuple(row['Names']) + (row['Researcher'],)
    rows = get_researcher_rows(name)
    if rows.empty and ',' not in name:
        rows = get_researcher_rows(as_stored_order(name))
    return rows, name, (name, as_stored_order(name))


class ExploreAPI(APIView):
    """One search's studies, broken down by a view, with industry ties per item.

    GET ?kind=funder|chemical|university|researcher&name=...&view=...
    Optional: inchikey, person (researcher row from /api/suggest/),
    industry=all|highlight|only, year_from, year_to, group (chemical
    group, chemicals view), funder_type (funders view).
    """

    def get(self, request):
        from .utils.explore import INDUSTRY_FILTERS

        kind = (request.GET.get('kind') or '').strip().lower()
        name = (request.GET.get('name') or '').strip()
        if kind not in EXPLORE_VIEWS:
            return Response({'success': False, 'error': f'kind must be one of {", ".join(EXPLORE_VIEWS)}'}, status=400)
        views = EXPLORE_VIEWS[kind]
        view = (request.GET.get('view') or views[0]).strip().lower()
        if view not in views:
            return Response({'success': False, 'error': f'view must be one of {", ".join(views)}'}, status=400)
        industry = (request.GET.get('industry') or 'all').strip().lower()
        if industry not in INDUSTRY_FILTERS:
            industry = 'all'
        group = request.GET.get('group') or 'All'
        if group not in CHEMICAL_GROUP_OPTIONS:
            group = 'All'
        inchikey = (request.GET.get('inchikey') or '').strip().upper()
        person = _int_param(request, 'person')
        if not name and not inchikey and person is None:
            return Response({'success': False, 'error': 'name is required'}, status=400)

        rows, shown, exclude = _entity_rows(kind, name, inchikey, person)
        if rows is None or rows.empty:
            return Response({'success': False, 'kind': kind, 'name': shown, 'message': f"No studies found for '{shown}'"})

        index = get_study_index()
        all_positions = [p for p in main.index.get_indexer(rows.index) if p >= 0]
        positions = index.filter_positions(
            all_positions, industry=industry,
            year_from=_int_param(request, 'year_from'), year_to=_int_param(request, 'year_to'),
        )
        items, total_items = index.view(
            positions, view,
            exclude=exclude if view in ('coauthors', 'funders') else (),
            chemical_group=group,
            funder_type=request.GET.get('funder_type') or 'all',
        )
        for item in items:
            if 'category' in item:
                item['category_label'] = get_category_display_name(item['category'])
        return Response({
            'success': True,
            'kind': kind,
            'name': shown,
            'view': view,
            'views': list(views),
            'studies': len(positions),
            'all_studies': len(set(all_positions)),
            'years': index.year_range(all_positions),
            'ties': index.tie_summary(positions),
            'items': items,
            'total_items': total_items,
        })


class SuggestAPI(APIView):
    """Typed suggestions for the search boxes: name, type and number of studies.

    GET ?kind=funder|chemical|university|researcher&q=...
    """

    _universities = None
    _chemical_key_labels = None

    @staticmethod
    def _merged_chemical_label(q):
        """The shown name of the entry ``q`` was merged into, or None."""
        from .utils.chemical_matching import _NAME_KEYS, canonical_names_by_inchikey

        name = normalize_chemical_name(q)
        merged = canonical_chemical_name(name)
        if not name or merged == name and name not in _NAME_KEYS:
            return None
        key = _NAME_KEYS.get(merged)
        if key:
            if SuggestAPI._chemical_key_labels is None:
                SuggestAPI._chemical_key_labels = canonical_names_by_inchikey(main)
            return SuggestAPI._chemical_key_labels.get(key)
        return chemical_display_name(merged)

    def get(self, request):
        from .utils.explore import is_university_name, rank_names, institutions_in_entry

        kind = (request.GET.get('kind') or '').strip().lower()
        q = (request.GET.get('q') or '').strip()
        if kind not in EXPLORE_VIEWS:
            return Response({'success': False, 'error': f'kind must be one of {", ".join(EXPLORE_VIEWS)}'}, status=400)
        if len(q) < 2:
            return Response({'success': True, 'suggestions': []})
        suggestions = []
        if kind == 'funder':
            for funder in rank_names(q, ALL_COMPANY_NAMES, FUNDER_STUDY_COUNTS):
                category = funder_category(funder)
                suggestions.append({
                    'name': funder, 'type': get_category_display_name(category), 'category': category,
                    'studies': int(FUNDER_STUDY_COUNTS.get(funder, 0)),
                })
        elif kind == 'chemical':
            folded = q.casefold()
            for cls in CHEMICAL_CLASSES:
                if folded in cls.label.casefold() or any(term.startswith(folded) for term in cls.terms):
                    suggestions.append({'name': cls.label, 'type': 'Class of chemicals', 'is_class': True})
            index = get_study_index()
            # An acronym or other name merged into another ("MeHg" ->
            # methylmercury, "nitric oxide" -> NO) suggests the merged entry first.
            merged = SuggestAPI._merged_chemical_label(q)
            if merged and merged in index.chemical_studies:
                suggestions.append({'name': merged, 'type': 'Chemical', 'studies': index.chemical_studies[merged]})
            for chemical in rank_names(q, list(index.chemical_studies), index.chemical_studies, limit=8 - len(suggestions[:3])):
                if chemical != merged:
                    suggestions.append({'name': chemical, 'type': 'Chemical', 'studies': index.chemical_studies[chemical]})
            suggestions = suggestions[:8]
        elif kind == 'university':
            index = get_study_index()
            if SuggestAPI._universities is None:
                SuggestAPI._universities = {
                    label: index.institution_studies[key]
                    for key, label in index.institution_label.items() if is_university_name(label)
                }
            for university in rank_names(q, list(SuggestAPI._universities), SuggestAPI._universities):
                suggestions.append({'name': university, 'type': 'University', 'studies': SuggestAPI._universities[university]})
        else:
            words = [w for w in re.split(r'[\s,]+', q.casefold()) if w]
            starts = [re.compile(r'(?:^|[\s,.\-])' + re.escape(word)) for word in words]
            found = []
            for position, (shown, count) in enumerate(zip(RESEARCHER_FOLDED, comparing_researchers['StudyCount'])):
                if all(word in shown for word in words):
                    # Names whose words start with what was typed come first ("Yang, Xin" before "Ouyang, Xin").
                    found.append((not all(p.search(shown) for p in starts), -int(count), position))
            for _, _, position in sorted(found)[:8]:
                row = comparing_researchers.iloc[position]
                place = institutions_in_entry(row['Affiliation'] or '')
                fallback = ', '.join(part.strip() for part in str(row['Affiliation'] or '').split(',')[:2]).strip(', ')
                suggestions.append({
                    'name': row['Researcher'], 'person': int(position),
                    'type': place[0] if place else (fallback or 'Affiliation unknown'),
                    'studies': int(row['StudyCount']),
                    'years': [None if pd.isna(row['FirstYear']) else int(row['FirstYear']),
                              None if pd.isna(row['LastYear']) else int(row['LastYear'])],
                })
        return Response({'success': True, 'suggestions': suggestions})


# Researcher names with every spelling, case folded, for SuggestAPI.
RESEARCHER_FOLDED = [
    ' '.join({str(row_name)} | {str(n) for n in names}).casefold()
    for row_name, names in zip(comparing_researchers['Researcher'], comparing_researchers['Names'])
]


class StudiesAPI(APIView):
    """The studies behind one search, with DOI links and industry ties, to read or download.

    GET ?kind=funder|chemical|university|researcher&name=... (inchikey,
    person as for /api/explore/). Filters: ties=all|any|funded|authored|both|none,
    industry=only (same as ties=any, from the search filters), year_from,
    year_to. sort=newest|oldest|title. Paged with offset and limit (at most
    500). download=csv returns every matching study as a CSV file, abstracts
    included.
    """

    def get(self, request):
        from django.http import HttpResponse
        from .utils import study_list

        kind = (request.GET.get('kind') or '').strip().lower()
        name = (request.GET.get('name') or '').strip()
        if kind not in EXPLORE_VIEWS:
            return Response({'success': False, 'error': f'kind must be one of {", ".join(EXPLORE_VIEWS)}'}, status=400)
        inchikey = (request.GET.get('inchikey') or '').strip().upper()
        person = _int_param(request, 'person')
        if not name and not inchikey and person is None:
            return Response({'success': False, 'error': 'name is required'}, status=400)
        ties_filter = (request.GET.get('ties') or 'all').strip().lower()
        if ties_filter not in study_list.TIE_FILTERS:
            ties_filter = 'all'
        if ties_filter == 'all' and (request.GET.get('industry') or '').strip().lower() == 'only':
            ties_filter = 'any'
        sort = (request.GET.get('sort') or 'newest').strip().lower()
        if sort not in study_list.SORTS:
            sort = 'newest'

        rows, shown, _ = _entity_rows(kind, name, inchikey, person)
        if rows is None or rows.empty:
            return Response({'success': False, 'kind': kind, 'name': shown, 'message': f"No studies found for '{shown}'"})

        index = get_study_index()
        ties = index.ties
        all_positions = [p for p in main.index.get_indexer(rows.index) if p >= 0]
        in_years = index.filter_positions(
            all_positions, year_from=_int_param(request, 'year_from'), year_to=_int_param(request, 'year_to'),
        )
        titles = main['Title'].tolist() if 'Title' in main.columns else None
        selected = study_list.select(in_years, ties.groups, ties.years, ties_filter, sort, titles)

        if (request.GET.get('download') or '').strip().lower() == 'csv':
            studies = [study_list.study_row(main, ties, p, with_abstract=True) for p in selected]
            response = HttpResponse(study_list.to_csv(studies), content_type='text/csv; charset=utf-8')
            response['Content-Disposition'] = f'attachment; filename="{study_list.file_name(kind, shown, ties_filter)}"'
            return response

        offset = max(0, _int_param(request, 'offset') or 0)
        limit = _int_param(request, 'limit') or 50
        limit = max(1, min(limit, 500))
        page = selected[offset:offset + limit]
        return Response({
            'success': True,
            'kind': kind,
            'name': shown,
            'ties': ties_filter,
            'sort': sort,
            'total': len(selected),
            'counts': study_list.tie_counts(in_years, ties.groups),
            'offset': offset,
            'limit': limit,
            'studies': [study_list.study_row(main, ties, p) for p in page],
        })
