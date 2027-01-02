import json
from unittest import TestCase
from unittest.mock import patch

import pandas as pd

from networkviewer.utils.company_classifications import ROLE_LABELS, get_company_classification_details, get_relationship_key


class CompanyClassificationDetailsTests(TestCase):
    def test_relationship_key_covers_every_supported_label(self):
        key = get_relationship_key()
        self.assertEqual({entry["relation_type"] for entry in key}, set(ROLE_LABELS))
        self.assertTrue(all(entry["label"] and entry["description"] for entry in key))
        tri = next(entry for entry in key if entry["relation_type"] == "tri_reporter")
        self.assertIn("does not establish a specific role", tri["description"])

    def test_reads_structured_record_case_insensitively(self):
        relationships = [{"relation_type": "importer", "data_source": "EPA CDR", "record_count": 2}]
        classifications = {"3m": {"category": "Company", "chemical_relationships": relationships}}
        details = get_company_classification_details("  3M  ", classifications)
        self.assertEqual(details["category"], "Company")
        self.assertEqual(details["chemical_relationships"], [{**relationships[0], "label": "Importer"}])
        self.assertNotIn("label", relationships[0])

    def test_supports_string_categories_and_unknown_names(self):
        classifications = {"agency": "Government"}
        self.assertEqual(get_company_classification_details("Agency", classifications), {
            "category": "Government", "chemical_relationships": [],
        })
        self.assertEqual(get_company_classification_details("Other", classifications), {
            "category": "Unknown", "chemical_relationships": [],
        })

    def test_does_not_guess_between_case_collisions(self):
        classifications = {"ABC": "Company", "abc": "Government"}
        self.assertEqual(get_company_classification_details("Abc", classifications)["category"], "Unknown")


class CompanySearchClassificationTests(TestCase):
    def test_company_response_includes_classification_in_connections_and_full_modes(self):
        from rest_framework.test import APIRequestFactory
        from networkviewer import api_views

        records = {"3m": {"category": "Company", "chemical_relationships": [{
            "relation_type": "downstream_processor", "company_id": "c1",
            "data_source": "EPA CDR", "record_count": 4,
        }]}}
        factory = APIRequestFactory()
        with patch.object(api_views, "ALL_COMPANY_NAMES", ["3m"]), \
             patch.object(api_views, "ALL_COMPANY_NAME_LOOKUP", {"3m": "3m"}), \
             patch.object(api_views, "company_classification_records", records), \
             patch.object(api_views, "get_company_funding_rows", return_value=pd.DataFrame({"DOI": ["test"]})), \
             patch.object(api_views, "show_company_connections", return_value={"Chemicals": []}), \
             patch.object(api_views, "show_company_network_pyvis", return_value=True), \
             patch.object(api_views, "load_graph_html", return_value="<html></html>"):
            for mode in ("connections", "full", "graph"):
                with self.subTest(mode=mode):
                    request = factory.post(f"/api/companies/?mode={mode}", {"company": "3M"}, format="json")
                    response = api_views.CompanySearchAPI.as_view()(request)
                    self.assertTrue(response.data["success"])
                    if mode == "graph":
                        self.assertNotIn("classification", response.data)
                        self.assertNotIn("relationship_key", response.data)
                    else:
                        # No Wikipedia text on funder pages.
                        self.assertIsNone(response.data["description"])
                        classification = response.data["classification"]
                        self.assertEqual(classification["category"], "Company")
                        self.assertEqual(classification["chemical_relationships"][0]["label"], "Reported downstream processing")
                        self.assertEqual(classification["chemical_relationships"][0]["data_source"], "EPA CDR")
                        self.assertEqual(len(response.data["relationship_key"]), len(ROLE_LABELS))

    def test_server_rendered_company_page_shows_sourced_relationships(self):
        from django.test import RequestFactory, override_settings
        from networkviewer import views

        request = RequestFactory().post("/company/", {"company": "3M"})
        records = {"3m": {"category": "Company", "chemical_relationships": [{
            "relation_type": "importer", "company_id": "c1",
            "data_source": "EPA CDR", "record_count": 4,
        }]}}
        with override_settings(DEBUG=True), \
             patch.object(views, "no_dup_comp", ["3m"]), \
             patch.object(views, "company_classification_records", records), \
             patch.object(views, "get_company_funding_rows", return_value=pd.DataFrame({"DOI": ["test"]})), \
             patch.object(views, "show_company_network_pyvis", return_value=True), \
             patch.object(views, "show_company_connections", return_value={"Chemicals": []}), \
             patch.object(views, "get_wikipedia_description_fundingsource", return_value=None):
            response = views.company_view(request)
        content = response.content.decode("utf-8")
        self.assertIn("Classification: Company", content)
        self.assertIn('<details open style="margin-top:16px;">', content)
        self.assertIn("Reported chemical relationships", content)
        self.assertIn("Importer", content)
        self.assertIn("EPA CDR", content)
        self.assertIn("Relationship key", content)
        self.assertIn("does not establish a specific role", content)

class CompanyAffiliationConnectionTests(TestCase):
    def test_authors_without_own_affiliation_do_not_make_a_blank_row(self):
        from networkviewer import network_functions as nf

        row = pd.DataFrame([{
            "Company": "Acme", "Affiliations": ["Acme Corp, Houston"], "Chemicals": [],
            "Researchers": ["A. One", "B. Two"], "Affs": ["", "Acme Corp, Houston"],
            "ResearcherDetails": [], "Universities": [], "Countries": [],
        }])
        rows = pd.DataFrame({
            "DOI": ["d1", "d2"],
            "Affiliations": ["Acme Corp, Houston", "Somewhere else"],
            "Authors": ["A. One; B. Two", "C. Three"],
        })
        with patch.object(nf, "_company_assoc_row", return_value=row), \
             patch.object(nf, "count_author_studies", return_value=1):
            connections = nf.show_company_connections("Acme", company_funding_rows=rows)
        self.assertEqual(connections["Affiliations"], ["Acme Corp, Houston (1)"])


class ChemicalMatchingTests(TestCase):
    CELLS = [
        "arsenic (Error); fe (XEEYBQQBJWHFJM-UHFFFAOYSA-N); h (UFHFLCQGNIYNRP-UHFFFAOYSA-N)",
        "hydrogen (UFHFLCQGNIYNRP-UHFFFAOYSA-N); e (Error); sulfate (QAOWNCQODCNURD-UHFFFAOYSA-L)",
        "Hydrogen (UFHFLCQGNIYNRP-UHFFFAOYSA-N); arsenic trioxide (Error)",
    ]

    def setUp(self):
        from networkviewer.utils import chemical_matching
        self.cm = chemical_matching
        self.df = pd.DataFrame({"DOI": ["a", "b", "c"], "Chemicals with InChIKey": self.CELLS})

    def test_short_names_do_not_match_inside_other_text(self):
        # "sa" appears inside almost every InChIKey; only exact entries count.
        self.assertTrue(self.cm.chemical_rows(self.df, "sa").empty)
        # Single letters ("e", "h") are dropped as pieces of formulas.
        self.assertTrue(self.cm.chemical_rows(self.df, "e").empty)

    def test_names_match_whole_entries_ignoring_case(self):
        self.assertEqual(list(self.cm.chemical_rows(self.df, "Arsenic")["DOI"]), ["a"])

    def test_inchikey_lookup_matches_any_name_with_that_key(self):
        rows = self.cm.chemical_rows(self.df, "UFHFLCQGNIYNRP-UHFFFAOYSA-N")
        # Study "a" names it only as the bare symbol "h", which is dropped.
        self.assertEqual(list(rows["DOI"]), ["b", "c"])

    def test_works_without_precomputed_tokens_and_with_them(self):
        tokenized = self.cm.add_chemical_tokens(self.df.copy())
        self.assertIn(self.cm.TOKENS_COLUMN, tokenized.columns)
        self.assertEqual(list(self.cm.chemical_rows(tokenized, "sulfate")["DOI"]), ["b"])

    def test_canonical_name_is_most_common_name_for_key(self):
        names = self.cm.canonical_names_by_inchikey(self.df)
        # Elements are shown with their symbol.
        self.assertEqual(names["UFHFLCQGNIYNRP-UHFFFAOYSA-N"], "Hydrogen (H)")

    def test_generic_terms(self):
        self.assertTrue(self.cm.is_generic_chemical(" Carbon "))
        self.assertFalse(self.cm.is_generic_chemical("pfos"))


class AuthorMatchingTests(TestCase):
    def setUp(self):
        from networkviewer.utils import author_matching
        self.am = author_matching
        self.df = pd.DataFrame({
            "DOI": ["a", "b", "c", "d"],
            "Authors": ["Smith, Jane; Li, Wei", "Jean\u2013Luc Picard; Smith,   John", None, "Wei Li"],
        })

    def _dois(self, name):
        return list(self.am.author_rows(self.df, name)["DOI"])

    def test_matches_substring_case_insensitively(self):
        self.assertEqual(self._dois("SMITH"), ["a", "b"])
        self.assertEqual(self._dois("li, wei"), ["a"])

    def test_normalizes_dashes_and_spaces(self):
        self.assertEqual(self._dois("jean-luc picard"), ["b"])
        self.assertEqual(self._dois("smith, john"), ["b"])

    def test_no_match_and_empty_name(self):
        self.assertEqual(self._dois("nobody"), [])
        self.assertEqual(self._dois(""), ["a", "b", "c", "d"])

    def test_same_as_original_rule(self):
        for name in ["wei", "li", "smith, j", "picard; smith", "d"]:
            expected = [
                doi for doi, authors in zip(self.df["DOI"], self.df["Authors"])
                if self.am.normalize_author_text(name) in self.am.normalize_author_text(authors)
            ]
            self.assertEqual(self._dois(name), expected, name)


class SubstringIndexTests(TestCase):
    def test_matches_plain_substring_search(self):
        import random
        from networkviewer.utils.substring_index import rows_containing

        random.seed(0)
        words = ["dept", "of", "chem", "univ", "a", "ab", "b c", "x"]
        values = [" ".join(random.choice(words) for _ in range(random.randint(0, 6))) for _ in range(200)]
        values += [None, float("nan"), "line\nbreak of chem", "  double  space of x "]
        df = pd.DataFrame({"Affiliations": values})
        targets = ["of chem", "dept of chem univ", "a", "b c", "", "of", "chem univ a", "break of",
                   "line\nbreak", "double  space", " of ", "univ a ab", "nothing here"]
        for target in targets:
            expected = df[df["Affiliations"].str.contains(target, na=False, regex=False)]
            got = rows_containing(df, "Affiliations", target)
            self.assertEqual(list(got.index), list(expected.index), repr(target))


class DataInfoTests(TestCase):
    def test_fingerprint_depends_on_content_only(self):
        from networkviewer.utils.data_info import dataframe_fingerprint

        a = pd.DataFrame({"DOI": ["x", "y"], "Year": [2020, 2021]})
        b = pd.DataFrame({"DOI": ["x", "y"], "Year": [2020, 2021]}, index=[5, 6])
        c = pd.DataFrame({"DOI": ["x", "z"], "Year": [2020, 2021]})
        self.assertEqual(dataframe_fingerprint(a), dataframe_fingerprint(b))
        self.assertNotEqual(dataframe_fingerprint(a), dataframe_fingerprint(c))

    def test_endpoint_reports_studies_and_sources(self):
        from rest_framework.test import APIRequestFactory
        from networkviewer import api_views

        api_views.DataInfoAPI._cached = None
        response = api_views.DataInfoAPI.as_view()(APIRequestFactory().get("/api/data-info/"))
        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertTrue(data["success"])
        self.assertGreater(data["studies"]["rows"], 0)
        self.assertIn("main.csv", data["data_sources"])
        self.assertEqual(set(data["funding_mentions_by_category"]), set(api_views.CATEGORY_ORDER))
        self.assertEqual(sum(j["studies"] for j in data["journals"]), data["studies"]["rows"])

    def test_journal_coverage_counts_each_journal(self):
        from networkviewer.utils.data_info import journal_coverage

        table = pd.DataFrame({
            "Journal": ["ES&T", "ES&T", "CRT", "ES&T"],
            "Year": [2002, 2024, 2010, "2003"],
        })
        self.assertEqual(journal_coverage(table), [
            {"name": "ES&T", "studies": 3, "first_year": 2002, "last_year": 2024},
            {"name": "CRT", "studies": 1, "first_year": 2010, "last_year": 2010},
        ])
        self.assertEqual(journal_coverage(pd.DataFrame({"Year": [2020]})), [])


class BuildMainCsvTests(TestCase):
    """scripts/build_main_csv.py stacks every journal's yearly files."""

    def test_loads_each_journal_with_its_name(self):
        import sys
        import tempfile
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
        import build_main_csv

        with tempfile.TemporaryDirectory() as folder:
            original = build_main_csv.LAST_YEAR
            build_main_csv.LAST_YEAR = 2017
            try:
                for key, (_, prefix, first) in build_main_csv.JOURNALS.items():
                    for year in range(first, 2018):
                        pd.DataFrame({"DOI": [f"10.1/{key}{year}"], "Title": ["t"]}).to_csv(
                            Path(folder) / f"{prefix}{year}_with_inchikeys_affil_fixed.csv", index=False)
                papers = build_main_csv.load_years(folder, ["est", "omega"])
            finally:
                build_main_csv.LAST_YEAR = original
        self.assertEqual(set(papers["Journal"]), {"Environmental Science & Technology", "ACS Omega"})
        self.assertEqual(len(papers), (2017 - 2002 + 1) + (2017 - 2016 + 1))

    def test_drops_company_listed_beside_its_own_foundation(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
        from build_main_csv import drop_company_beside_own_foundation as drop

        self.assertEqual(drop("Novo Nordisk; NIH; Novo Nordisk Fonden"), "NIH; Novo Nordisk Fonden")
        self.assertEqual(drop("H. Lundbeck A/S; Lundbeck Foundation"), "Lundbeck Foundation")
        self.assertEqual(drop("Novo Nordisk Pharma; Sanofi"), "Novo Nordisk Pharma; Sanofi")
        self.assertEqual(drop("Pfizer"), "Pfizer")
        cdc = "Centers for Disease Control and Prevention; Centers for Disease Control and Prevention Foundation"
        self.assertEqual(drop(cdc), cdc)


class FundingStatsTests(TestCase):
    def test_counts_each_funder_once_per_study_and_skips_placeholders(self):
        from networkviewer.api_views import compute_funding_stats

        sources = [
            "nsf; nsf; dow",          # nsf listed twice for two grants
            "nsf; mystery fund",
            "not found",
            "",
        ]
        classifications = {"nsf": "Government", "dow": "Company"}
        totals, by_category, summary = compute_funding_stats(sources, classifications)
        self.assertEqual(by_category["Government"]["nsf"], 2)
        self.assertEqual(totals["Government"], 2)
        self.assertEqual(totals["Company"], 1)
        self.assertEqual(totals["Unknown"], 1)
        self.assertNotIn("not found", by_category["Unknown"])
        self.assertEqual(summary["studiesWithFunding"], 2)
        self.assertEqual(summary["studiesWithoutFunding"], 2)
        self.assertEqual(summary["studiesByCategory"]["Government"], 2)
        self.assertEqual(summary["studiesByCategory"]["Company"], 1)


class IndustryNonprofitCategoryTests(TestCase):
    def test_industry_nonprofits_are_their_own_category(self):
        from networkviewer.api_views import compute_funding_stats
        from networkviewer.network_functions import (
            company_classification_dict,
            get_category_color,
            get_category_display_name,
        )

        self.assertEqual(company_classification_dict["health effects institute"], "Industry Nonprofit")
        self.assertEqual(company_classification_dict["american chemistry council"], "Industry Nonprofit")
        self.assertEqual(get_category_display_name("Industry Nonprofit"), "Industry-backed")
        self.assertEqual(get_category_display_name("Company"), "Corporate")
        self.assertNotEqual(get_category_color("Industry Nonprofit"), get_category_color("Unknown-ish"))

        totals, by_category, summary = compute_funding_stats(
            ["nsf; health effects institute", "health effects institute"],
            {"nsf": "Government", "health effects institute": "Industry Nonprofit"},
        )
        self.assertEqual(totals["Industry Nonprofit"], 2)
        self.assertEqual(summary["studiesByCategory"]["Industry Nonprofit"], 2)
        # The drill-down endpoint looks categories up with str.title().
        self.assertEqual("industry nonprofit".title(), "Industry Nonprofit")


class LiveFundingTableTests(TestCase):
    def test_table_matches_classifications_and_counts_studies(self):
        from networkviewer.network_functions import (
            company_classification_dict,
            get_funding_source_row,
            load_funding_source_table_for_category,
        )

        table = load_funding_source_table_for_category('all', top_n=1000000)
        self.assertGreater(len(table), 0)
        self.assertTrue((table['study_count'].diff().dropna() <= 0).all())
        self.assertNotIn('not found', set(table['company'].str.lower()))
        for _, row in table.head(200).iterrows():
            self.assertEqual(row['classification'], company_classification_dict.get(row['company'], 'Unknown'))

        industry = load_funding_source_table_for_category('industry nonprofit', top_n=10)
        self.assertTrue((industry['classification'] == 'Industry Nonprofit').all())

        top = table.iloc[0]
        details = get_funding_source_row(top['company'])
        self.assertEqual(details['study_count'], top['study_count'])
        self.assertIsInstance(details['top_chemicals'], str)


class FunderAliasTests(TestCase):
    def setUp(self):
        # Test the NSF rules alone, without the spellings learned from the data.
        from unittest import mock
        from networkviewer.utils import funder_aliases
        patcher = mock.patch.dict(funder_aliases._PREFERRED, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_nsf_divisions_merge_into_nsf_once_per_study(self):
        from networkviewer.utils.funder_aliases import canonicalize_funding_text

        text = "division of chemistry; national science foundation; dow; directorate for engineering"
        self.assertEqual(canonicalize_funding_text(text), "National Science Foundation; dow")

    def test_non_nsf_divisions_are_left_alone(self):
        from networkviewer.utils.funder_aliases import canonical_funder

        self.assertEqual(
            canonical_funder("division of cancer prevention, national cancer institute"),
            "division of cancer prevention, national cancer institute",
        )

    def test_classified_lists_drop_placeholders_and_merge_divisions(self):
        from networkviewer.utils.funder_aliases import canonicalize_classified_funders

        items = [
            "not found [Unknown]",
            "division of chemistry [Government]",
            "national science foundation [Government]",
            "nsf career [Unknown]",
            "shell [Company]",
        ]
        self.assertEqual(
            canonicalize_classified_funders(items),
            ["National Science Foundation [Government]", "Shell [Company]"],
        )

    def test_funder_lists_use_current_classifications(self):
        from networkviewer.utils.funder_aliases import refresh_funder_categories

        items = ["health effects institute [Unknown]", "mystery fund [Unknown]"]
        self.assertEqual(
            refresh_funder_categories(items, {"health effects institute": "Industry Nonprofit"}),
            ["health effects institute [Industry Nonprofit]", "mystery fund [Unknown]"],
        )


class FunderMergeTests(TestCase):
    def setUp(self):
        # Keep the spellings learned from the loaded data intact for other tests.
        from unittest import mock
        from networkviewer.utils import funder_aliases
        for patcher in (mock.patch.dict(funder_aliases._PREFERRED), mock.patch.dict(funder_aliases._MEMBERS)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_spelling_variants_share_a_key(self):
        from networkviewer.utils.funder_aliases import name_key

        self.assertEqual(name_key('The Dow Chemical Company'), name_key('Dow Chemical Company'))
        self.assertEqual(name_key('Total S.A.'), name_key('Total'))
        self.assertEqual(
            name_key('Department for Environment, Food and Rural Affairs (Defra)'),
            name_key('Department for Environment, Food and Rural Affairs'),
        )
        self.assertEqual(name_key('Hydro-Québec'), name_key('Hydro-Quebec'))
        self.assertEqual(name_key('Procter & Gamble'), name_key('Procter and Gamble'))

    def test_different_funders_keep_different_keys(self):
        from networkviewer.utils.funder_aliases import name_key

        pairs = [
            ('Ministry of Environment', 'Ministry of the Environment'),
            ('Natural Resources Canada', 'Canadian Natural Resources Limited'),
            ('Southern Marine Science and Engineering Guangdong Laboratory (Zhuhai)',
             'Southern Marine Science and Engineering Guangdong Laboratory (Guangzhou)'),
            ('Merck', 'Merck KGaA'),
        ]
        for a, b in pairs:
            self.assertNotEqual(name_key(a), name_key(b), (a, b))

    def test_studies_show_the_most_used_spelling_once(self):
        from networkviewer.utils.funder_aliases import canonicalize_funding_text, merge_funder_variants

        texts = [
            'Dow Chemical Company; National Science Foundation',
            'Dow Chemical Company',
            'The Dow Chemical Company; Dow Chemical Company',
        ]
        merge_funder_variants(texts)
        self.assertEqual(canonicalize_funding_text(texts[2]), 'Dow Chemical Company')

    def test_hand_checked_merges(self):
        from networkviewer.utils.funder_aliases import canonical_funder

        self.assertEqual(canonical_funder('ExxonMobil Research and Engineering Company'), 'Exxon Mobil Corporation')
        self.assertEqual(canonical_funder('Statoil'), 'Equinor')
        self.assertEqual(canonical_funder('Total S.A.'), 'TotalEnergies')
        # Corporate foundations stay separate from their company.
        self.assertEqual(canonical_funder('ExxonMobil Foundation'), 'ExxonMobil Foundation')
        self.assertEqual(canonical_funder('Dow Corning Corporation'), 'Dow Corning Corporation')

    def test_hand_merge_lists_have_no_conflicts(self):
        from networkviewer.utils.funder_aliases import name_key
        from networkviewer.utils.funder_merges import FUNDER_MERGES

        seen = {}
        for canonical, variants in FUNDER_MERGES.items():
            for name in (canonical,) + tuple(variants):
                key = name_key(name)
                self.assertIn(seen.setdefault(key, canonical), (canonical,), name)

    def test_bare_epa_is_us_epa_unless_no_us_author(self):
        from networkviewer.utils.funder_aliases import resolve_us_epa

        us = 'Dept. of Civil Engineering, University of Minnesota, Minneapolis, Minnesota 55455'
        irish = 'Ryan Institute, National University of Ireland Galway, Ireland'
        self.assertEqual(resolve_us_epa('Environmental Protection Agency; NSF', us),
                         'U.S. Environmental Protection Agency; NSF')
        self.assertEqual(resolve_us_epa('Environmental Protection Agency', 'Not Found | Not Found'),
                         'U.S. Environmental Protection Agency')
        self.assertEqual(resolve_us_epa('Environmental Protection Agency', irish), 'Environmental Protection Agency')
        self.assertEqual(resolve_us_epa('California Environmental Protection Agency', us),
                         'California Environmental Protection Agency')

    def test_merged_funder_inherits_category(self):
        from networkviewer.utils.funder_aliases import inherit_merged_categories, merge_funder_variants

        merge_funder_variants(['Total; Statoil', 'Total S.A.'])
        categories = {'Total': 'Company', 'Statoil': 'Company'}
        records = {}
        self.assertEqual(inherit_merged_categories(categories, records), 2)
        self.assertEqual(categories['TotalEnergies'], 'Company')
        self.assertEqual(records['Equinor'], 'Company')


class GraphStyleTests(TestCase):
    def test_nodes_sized_by_studies_with_full_labels(self):
        from pyvis.network import Network
        from networkviewer.utils.graph_style import style_network

        long_name = 'national institute of environmental health sciences and some more words'
        net = Network(notebook=True)
        net.add_node('center', label='center', color='red', shape='ellipse', size=55)
        net.add_node('big', label='big', color='#DD403A', shape='ellipse', size=15)
        net.add_node(long_name, label=long_name, color='lightgreen', shape='ellipse')
        net.add_edge('center', 'big', width=40, title='Studies: 40')
        net.add_edge('center', long_name, width=1, title='Studies: 1')
        style_network(net, 'center')

        nodes = {node['id']: node for node in net.nodes}
        self.assertTrue(all(node['shape'] == 'dot' for node in nodes.values()))
        self.assertGreater(nodes['big']['size'], nodes[long_name]['size'])
        self.assertEqual(nodes[long_name]['label'], long_name)
        self.assertEqual(nodes['big']['color']['background'], '#DD403A')
        edges = {edge['to']: edge for edge in net.edges}
        self.assertLess(edges['big']['length'], edges[long_name]['length'])
        self.assertLess(edges['big']['width'], 6)
        self.assertEqual(edges['big']['title'], 'Studies: 40')


class DerivedTablesTests(TestCase):
    """Lookup tables built from main (utils/derived_tables.py)."""

    def setUp(self):
        self.main = pd.DataFrame([
            {
                'DOI': '10.1/a',
                'Authors': 'smith, ann, lee, bo',
                'Affiliations': 'univ a, usa | not found',
                'Funding Sources': 'fund x; not found; fund x',
                'Chemicals with InChIKey': 'pfoa (sngrezuhaywors-uhfffaoysa-n); goethite (Not Found)',
            },
            {
                'DOI': '10.1/b',
                'Authors': 'smith, ann, glenn, , cruz, dee',
                'Affiliations': 'univ a, usa | lab b | univ c',
                'Funding Sources': 'not found',
                'Chemicals with InChIKey': '',
            },
        ])

    def test_chemicals_grouped_by_inchikey_or_name(self):
        from networkviewer.utils.derived_tables import build_chem_per_row
        table = build_chem_per_row(self.main).set_index('inchikey')
        self.assertEqual(table.loc['SNGREZUHAYWORS-UHFFFAOYSA-N', 'chemical'], ['pfoa'])
        self.assertEqual(table.loc['SNGREZUHAYWORS-UHFFFAOYSA-N', 'company'], ['fund x [Unknown]'])
        self.assertEqual(table.loc['Error', 'chemical'], ['goethite'])

    def test_placeholders_and_broken_author_names_are_skipped(self):
        from networkviewer.utils.derived_tables import build_comparing_researchers, build_comparing_unis
        unis = build_comparing_unis(self.main).set_index('University')
        self.assertNotIn('not found', unis.index)
        self.assertEqual(unis.loc['univ a, usa', 'Companies'], ['fund x [Unknown]'])
        researchers = build_comparing_researchers(self.main)
        self.assertNotIn(', ', set(researchers['Researcher']))
        # "glenn, " is dropped but cruz keeps her own affiliation.
        cruz = researchers[researchers['Researcher'] == 'cruz, dee'].iloc[0]
        self.assertEqual(cruz['Affiliation'], 'univ c')
        smith = researchers[researchers['Researcher'] == 'smith, ann'].iloc[0]
        self.assertEqual(smith['Papers'], [0, 1])

    def test_collaborators_are_found_on_demand(self):
        from networkviewer.utils.derived_tables import build_comparing_researchers, with_collaborators
        researchers = build_comparing_researchers(self.main)
        smith = with_collaborators(self.main, researchers[researchers['Researcher'] == 'smith, ann'])
        names = [entry['Researcher'] for entry in smith.iloc[0]['Collaborators']]
        self.assertEqual(names, ['lee, bo', 'cruz, dee'])

    def test_company_assoc_lists_each_funder_once(self):
        from networkviewer.utils.derived_tables import build_company_assoc
        table = build_company_assoc(self.main)
        self.assertEqual(table['Company'].tolist(), ['fund x'])
        row = table.iloc[0]
        self.assertEqual(row['Affiliations'], ['univ a, usa'])
        self.assertEqual(row['Researchers'], ['smith, ann', 'lee, bo'])

    def test_cached_tables_are_reused_until_the_key_changes(self):
        import os
        import tempfile
        from networkviewer.utils import derived_tables
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'derived_tables.pkl.gz')
            first = derived_tables.build_all_cached(self.main, path, 'key-1')
            self.assertTrue(os.path.exists(path))
            with patch.object(derived_tables, 'build_all', side_effect=AssertionError('rebuilt')):
                again = derived_tables.build_all_cached(self.main, path, 'key-1')
            self.assertEqual(again['company_assoc']['Company'].tolist(), first['company_assoc']['Company'].tolist())
            with patch.object(derived_tables, 'build_all', return_value={'rebuilt': True}) as build:
                changed = derived_tables.build_all_cached(self.main, path, 'key-2')
            build.assert_called_once()
            self.assertEqual(changed, {'rebuilt': True})

    def test_unreadable_cache_is_rebuilt(self):
        import os
        import tempfile
        from networkviewer.utils.derived_tables import build_all_cached
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'derived_tables.pkl.gz')
            with open(path, 'wb') as handle:
                handle.write(b'not a pickle')
            tables = build_all_cached(self.main, path, 'key')
            self.assertEqual(tables['company_assoc']['Company'].tolist(), ['fund x'])


class ResearcherIdentityTests(TestCase):
    """Author names grouped into people (utils/researcher_identity.py)."""

    STOCKHOLM = 'Department of Environmental Science, Stockholm University, SE-10691 Stockholm, Sweden'
    BLOCK = ('Department of Applied Environmental Science (ITM), Stockholm University, SE-10691 Stockholm, '
             'Sweden, E. I. du Pont de Nemours & Co., Inc., P.O. Box 80023, Wilmington, Delaware 19805, and '
             'Institute for Chemical and Bioengineering, ETH Zurich, CH-8093 Zurich, Switzerland')

    def _table(self, rows, orcids=None):
        from networkviewer.utils.derived_tables import build_comparing_researchers
        main = pd.DataFrame([
            {'Funding Sources': '', 'Chemicals with InChIKey': '', 'Year': 2010 + i, **row}
            for i, row in enumerate(rows)
        ])
        return build_comparing_researchers(main, orcids=orcids or {})

    def test_one_person_across_spellings_and_addresses(self):
        table = self._table([
            {'DOI': '10.1/1', 'Authors': 'Cousins, Ian T., Scheringer, Martin',
             'Affiliations': f'{self.STOCKHOLM} | ETH Zurich, Switzerland'},
            {'DOI': '10.1/2', 'Authors': 'Cousins, Ian T., Wang, Zhanyun',
             'Affiliations': 'Stockholm University, Svante Arrhenius väg 8, Stockholm, Sweden | ETH Zurich'},
            # Pre-2011 style: one combined block repeated for every author.
            {'DOI': '10.1/3', 'Authors': 'Armitage, James, Cousins, I., Buck, Robert C.',
             'Affiliations': ' | '.join([self.BLOCK] * 3)},
        ])
        cousins = table[table['Researcher'] == 'Cousins, Ian T.']
        self.assertEqual(len(cousins), 1)
        row = cousins.iloc[0]
        self.assertEqual(row['StudyCount'], 3)
        self.assertEqual(row['Names'], ['Cousins, Ian T.', 'Cousins, I.'])
        # The combined block is not shown as anyone's own affiliation.
        self.assertNotIn(self.BLOCK, row['Affiliations'])
        self.assertEqual(row['SharedAffiliations'], [self.BLOCK])
        buck = table[table['Researcher'] == 'Buck, Robert C.'].iloc[0]
        self.assertEqual(buck['Affiliation'], '')

    def test_same_name_different_people_are_kept_apart(self):
        # A common family name and the same first name, at different places,
        # with no shared co-author: two people.
        table = self._table([
            {'DOI': '10.1/1', 'Authors': 'Wei, Jing, Chen, Lei',
             'Affiliations': 'Monash University, Clayton, Australia | Monash University'},
            {'DOI': '10.1/2', 'Authors': 'Wei, Jing, Tan, Hui',
             'Affiliations': 'Nanyang Technological University, Singapore | NTU'},
            # "Wei" is a common family name in the data.
            *[{'DOI': f'10.2/{i}', 'Authors': f'Wei, Given{i}', 'Affiliations': ''} for i in range(45)],
        ])
        self.assertEqual(len(table[table['Researcher'] == 'Wei, Jing']), 2)

    def test_rare_name_at_two_places_is_one_person(self):
        table = self._table([
            {'DOI': '10.1/1', 'Authors': 'Abrahamsson, Dimitri', 'Affiliations': self.STOCKHOLM},
            {'DOI': '10.1/2', 'Authors': 'Abrahamsson, Dimitri', 'Affiliations': 'University of California, San Francisco'},
        ])
        row = table[table['Researcher'] == 'Abrahamsson, Dimitri']
        self.assertEqual(len(row), 1)
        # Equal use: the most recent affiliation comes first.
        self.assertEqual(row.iloc[0]['Affiliation'], 'University of California, San Francisco')

    def test_orcid_joins_and_separates(self):
        orcids = {
            '10.1/1': {0: ('li', '0000-0000-0000-0001')},
            '10.1/2': {0: ('li', '0000-0000-0000-0002')},
            '10.1/3': {0: ('li', '0000-0000-0000-0001')},
        }
        table = self._table([
            # Same institution, but different ORCID iDs: two people.
            {'DOI': '10.1/1', 'Authors': 'Li, Li, Ma, Bo', 'Affiliations': 'University of Toronto | X'},
            {'DOI': '10.1/2', 'Authors': 'Li, Li, Ma, Bo', 'Affiliations': 'University of Toronto | X'},
            # Different institution, same iD: one person.
            {'DOI': '10.1/3', 'Authors': 'Li, Li', 'Affiliations': 'Lawrence Berkeley National Laboratory'},
        ], orcids=orcids)
        people = table[table['Researcher'] == 'Li, Li'].set_index('ORCID')
        self.assertEqual(sorted(people.index), ['0000-0000-0000-0001', '0000-0000-0000-0002'])
        self.assertEqual(people.loc['0000-0000-0000-0001', 'StudyCount'], 2)

    def test_hyphenated_and_middle_names_are_not_mixed_up(self):
        from networkviewer.utils.researcher_identity import given_compatible, split_name
        self.assertFalse(given_compatible(split_name('Wang, Wei')[1], split_name('Wang, Wei-Ning')[1]))
        self.assertFalse(given_compatible(split_name('Smith, James A.')[1], split_name('Smith, James D.')[1]))
        self.assertTrue(given_compatible(split_name('Cousins, I.')[1], split_name('Cousins, Ian T.')[1]))
        self.assertFalse(given_compatible(split_name('Cousins, Ian')[1], split_name('Cousins, Ivan')[1]))

    def test_author_with_two_places_does_not_shift_the_others(self):
        # Author 1 lists two places joined by ";". Splitting that entry used
        # to give every later author the address of the author before them.
        from networkviewer.utils.derived_tables import build_comparing_researchers
        main = pd.DataFrame([{
            'DOI': '10.1/1', 'Funding Sources': '', 'Chemicals with InChIKey': '', 'Year': 2015,
            'Authors': 'Xiao, Ruiyang, Hu, Wei-Ping, MacLeod, Matthew',
            'Affiliations': ('Central South University, Changsha, China; National Engineering Center, Changsha, China'
                             ' | National Chung Cheng University, Chia-Yi, Taiwan | Stockholm University, Sweden'),
        }])
        table = build_comparing_researchers(main, is_country=lambda text: text.strip() in {'China', 'Taiwan', 'Sweden'},
                                            orcids={}).set_index('Researcher')
        self.assertEqual(table.loc['MacLeod, Matthew', 'Affiliation'], 'Stockholm University, Sweden')
        self.assertEqual(table.loc['Hu, Wei-Ping', 'Affiliation'], 'National Chung Cheng University, Chia-Yi, Taiwan')

    def test_punctuation_only_affiliation_is_missing(self):
        from networkviewer.utils.derived_tables import tidy_affiliation
        self.assertEqual(tidy_affiliation('.'), '')
        self.assertEqual(tidy_affiliation('Stockholm University , , Svante Arrhenius väg 8 , ,'),
                         'Stockholm University, Svante Arrhenius väg 8')


class UniversityProfileTests(TestCase):
    """A typed university name gathers every affiliation that contains it."""

    def test_merges_matching_affiliations_case_insensitively(self):
        from networkviewer.utils.derived_tables import merge_university_rows
        from networkviewer.utils.substring_index import rows_containing

        unis = pd.DataFrame([
            {'University': 'dept of chemistry, university of chicago, chicago, illinois',
             'Chemicals': ['uranium', 'lead'], 'Companies': ['fund x [Government]']},
            {'University': 'university of chicago, chicago, illinois 60637, united states',
             'Chemicals': ['lead', 'mercury'], 'Companies': ['fund y [Foundation]', 'fund x [Government]']},
            {'University': 'university of michigan, ann arbor',
             'Chemicals': ['benzene'], 'Companies': ['fund z [Company]']},
        ])
        lower = lambda value: value.lower() if isinstance(value, str) else ''
        matches = rows_containing(unis, 'University', 'University of Chicago', normalize=lower)
        merged = merge_university_rows(matches, 'University of Chicago')
        self.assertEqual(len(merged), 1)
        row = merged.iloc[0]
        self.assertEqual(row['University'], 'University of Chicago')
        self.assertEqual(row['Chemicals'], ['uranium', 'lead', 'mercury'])
        self.assertEqual(row['Companies'], ['fund x [Government]', 'fund y [Foundation]'])

        none = rows_containing(unis, 'University', 'Nowhere University', normalize=lower)
        self.assertTrue(merge_university_rows(none, 'Nowhere University').empty)


class FunderNameRepairTests(TestCase):
    """scripts/funder_names.py puts back letters CrossRef stored as '?'."""

    def test_repairs_question_marks_and_mojibake(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
        from funder_names import FunderNameRepair

        cells = [
            'Bundesministerium für Bildung und Forschung; Vetenskapsrådet',
            'Stiftelsen för Strategisk Forskning; Natural Resources Canada',
            'Bundesministerium f?r Bildung und Forschung; Vetenskapsr??det',
            'Stiftelsen f?r?Strategisk Forskning; Canada?s Oil Sands Innovation Alliance',
            'Det Frie ForskningsrÃ¥d; Not Found',
        ]
        repair = FunderNameRepair(cells, reference_texts=['institut für umwelt, universität bremen'])
        self.assertEqual(repair.repair_cell(cells[2]),
                         'Bundesministerium für Bildung und Forschung; Vetenskapsrådet')
        self.assertEqual(repair.repair_cell(cells[3]),
                         'Stiftelsen för Strategisk Forskning; Canada’s Oil Sands Innovation Alliance')
        self.assertEqual(repair.repair_cell(cells[4]), 'Det Frie Forskningsråd; Not Found')
        self.assertEqual(repair.repair_name('Universit?t Bremen'), 'Universität Bremen')
        # A '?' nothing explains is left alone rather than guessed.
        self.assertEqual(repair.repair_name('Xyz?q Fund'), 'Xyz?q Fund')


class DisplayCaseTests(TestCase):
    """Names keep their published capitals, one spelling per name."""

    def test_unify_case_picks_the_most_common_spelling(self):
        from networkviewer.utils.display_case import unify_case

        affiliations = pd.Series([
            'Dept. of Chemistry, University of Toronto, Canada | UNIVERSITY OF TORONTO, Canada',
            'University of Toronto, Canada',
            '',
        ])
        self.assertEqual(
            unify_case(affiliations, 'Affiliations').tolist(),
            ['Dept. of Chemistry, University of Toronto, Canada | University of Toronto, Canada',
             'University of Toronto, Canada', ''],
        )
        funders = pd.Series(['national science foundation; Shell', 'National Science Foundation'])
        self.assertEqual(
            unify_case(funders, 'Funding Sources').tolist(),
            ['National Science Foundation; Shell', 'National Science Foundation'],
        )

    def test_case_insensitive_dict(self):
        from networkviewer.utils.display_case import CaseInsensitiveDict

        classifications = CaseInsensitiveDict({'health effects institute': 'Industry Nonprofit'})
        self.assertEqual(classifications.get('Health Effects Institute'), 'Industry Nonprofit')
        self.assertIn('HEALTH EFFECTS INSTITUTE', classifications)
        self.assertIsNone(classifications.get('Shell'))


class ResearcherNameTests(TestCase):
    """Typed researcher names match "Last, First" names either way round."""

    def test_matching_names(self):
        from networkviewer.utils.researcher_names import matching_names

        names = ['Nikiforov, Vladimir A.', 'Nikiforov, Vladimir', 'Nikiforov, Anton',
                 'Abrahamsson, Dimitri', 'Oduro, Abraham']
        self.assertEqual(matching_names('Dimitri Abrahamsson', names), ['Abrahamsson, Dimitri'])
        self.assertEqual(matching_names('abrahamsson, dimitri', names), ['Abrahamsson, Dimitri'])
        self.assertEqual(matching_names('Abrahamsson Dimitri', names), ['Abrahamsson, Dimitri'])
        self.assertEqual(matching_names('Vladimir Nikiforov', names),
                         ['Nikiforov, Vladimir A.', 'Nikiforov, Vladimir'])
        self.assertEqual(matching_names('V. A. Nikiforov', names), ['Nikiforov, Vladimir A.'])
        # The exact stored name wins over looser readings.
        self.assertEqual(matching_names('Nikiforov, Vladimir', names), ['Nikiforov, Vladimir'])
        self.assertEqual(matching_names('Nikiforov', names), names[:3])
        self.assertEqual(matching_names('Anna Nikiforov', names), [])


class FunderRuleTests(TestCase):
    def test_names_point_to_categories(self):
        from networkviewer.utils.funder_rules import classify_by_name
        cases = {
            "State Key Laboratory of Urban Water Resource and Environment": "Government",
            "Ministerio de Ciencia e Innovación": "Government",
            "Agencia Estatal de Investigación, Ministerio de Ciencia, Innovación y Universidades": "Government",
            "Det Frie Forskningsråd": "Government",
            "Ohio Sea Grant College Program, Ohio State University": "Government",
            "Program for New Century Excellent Talents in University": "Government",
            "100 Talents Program of Tongji University": "University",
            "Sveriges Lantbruksuniversitet": "University",
            "Institute for Critical Technology and Applied Science, Virginia Tech": "University",
            "Stiftelsen för Strategisk Forskning": "Foundation",
            "Maj ja Tor Nesslingin Säätiö": "Foundation",
            "National Geographic Air and Water Conservation Fund": "Foundation",
            "Total S.A.": "Company",
            "Canadian Natural Resources Limited": "Company",
            "Procter and Gamble": "Company",
            "Shell": "Company",
            "ExxonMobil Foundation": "Industry Nonprofit",
            "Dow Chemical Company Foundation": "Industry Nonprofit",
            "Ford Foundation": "Foundation",
            "Total Phosphorus Program": "Government",
            "China Pharmaceutical University": "University",
            "Beijing University of Chemical Technology": "University",
            "Universal Display Corporation": "Company",
            "ExxonMobil research grant for Rutgers University": "Company",
            "Hauser Bears": "Unknown",
        }
        for name, category in cases.items():
            with self.subTest(name=name):
                self.assertEqual(classify_by_name(name), category)

    def test_fill_only_changes_unknown_names(self):
        from networkviewer.utils.display_case import CaseInsensitiveDict
        from networkviewer.utils.funder_rules import fill_unknown_categories
        records = CaseInsensitiveDict({
            "ministry of magic": "Foundation",
            "acme ltd": {"category": "Unknown", "chemical_relationships": [{"relation_type": "importer"}]},
        })
        categories = CaseInsensitiveDict({"ministry of magic": "Foundation", "acme ltd": "Unknown"})
        filled = fill_unknown_categories(
            categories, records, ["Ministry of Magic", "Acme Ltd", "Stiftelsen X", "Hauser Bears", ""])
        self.assertEqual(filled, 2)
        self.assertEqual(categories["Ministry of Magic"], "Foundation")
        self.assertEqual(categories["Acme Ltd"], "Company")
        self.assertEqual(records["acme ltd"]["category"], "Company")
        self.assertEqual(records["acme ltd"]["chemical_relationships"], [{"relation_type": "importer"}])
        self.assertEqual(categories["stiftelsen x"], "Foundation")
        self.assertNotIn("Hauser Bears", categories)


class FunderProfileTests(TestCase):
    """The sourced track-record profiles in data/funder_profiles.json."""

    def setUp(self):
        import json
        from networkviewer.utils import funder_profiles
        self.module = funder_profiles
        with open(funder_profiles.PROFILES_FILE, encoding='utf-8') as f:
            self.data = json.load(f)

    def test_every_entry_is_dated_and_sourced(self):
        import datetime
        for profile in self.data['profiles']:
            with self.subTest(funder=profile['funder']):
                self.assertTrue(profile['summary'].strip())
                datetime.date.fromisoformat(profile['last_reviewed'])
                for source in profile.get('summary_sources', []):
                    self.assertTrue(source['label'].strip())
                    self.assertTrue(source['url'].startswith('https://'), source['url'])
                # A short profile (no dated entries) must still cite its summary.
                self.assertTrue(profile['record'] or profile.get('summary_sources'))
                for entry in profile['record']:
                    self.assertTrue(entry['period'].strip())
                    self.assertTrue(entry['what'].strip())
                    self.assertTrue(entry['outcome'].strip())
                    self.assertTrue(entry['sources'])
                    for source in entry['sources']:
                        self.assertTrue(source['label'].strip())
                        self.assertTrue(source['url'].startswith('https://'), source['url'])

    def test_description_only_profiles_cite_their_description(self):
        for profile in self.data['profiles']:
            review = profile.get('review')
            with self.subTest(funder=profile['funder']):
                self.assertIn(review, (None, 'description'))
                if review == 'description':
                    self.assertEqual(profile['record'], [])
                    self.assertTrue(profile.get('summary_sources'))

    def test_aliases_are_unique_across_profiles(self):
        seen = {}
        for profile in self.data['profiles']:
            for name in [profile['funder']] + profile.get('aliases', []):
                key = ' '.join(name.split()).casefold()
                self.assertNotIn(key, seen, f"{name} is in both {seen.get(key)} and {profile['funder']}")
                seen[key] = profile['funder']

    def test_lookup_ignores_case_and_spacing_and_hides_aliases(self):
        profile = self.module.get_funder_profile('  The Dow  Chemical Company ')
        self.assertEqual(profile['funder'], 'Dow Chemical')
        self.assertNotIn('aliases', profile)
        self.assertIsNone(self.module.get_funder_profile('Dow Corning Corporation'))

    def test_company_search_returns_profile(self):
        from rest_framework.test import APIRequestFactory
        from networkviewer import api_views

        factory = APIRequestFactory()
        with patch.object(api_views, "ALL_COMPANY_NAMES", ["DuPont"]), \
             patch.object(api_views, "ALL_COMPANY_NAME_LOOKUP", {"dupont": "DuPont"}), \
             patch.object(api_views, "company_classification_records", {"DuPont": "Company"}), \
             patch.object(api_views, "get_company_funding_rows", return_value=pd.DataFrame({"DOI": ["test"]})), \
             patch.object(api_views, "show_company_connections", return_value={"Chemicals": []}), \
             patch.object(api_views, "show_company_network_pyvis", return_value=True), \
             patch.object(api_views, "load_graph_html", return_value="<html></html>"):
            for mode in ("connections", "full", "graph"):
                with self.subTest(mode=mode):
                    request = factory.post(f"/api/companies/?mode={mode}", {"company": "dupont"}, format="json")
                    response = api_views.CompanySearchAPI.as_view()(request)
                    if mode == "graph":
                        self.assertNotIn("profile", response.data)
                    else:
                        self.assertEqual(response.data["profile"]["funder"], "DuPont")


class ChemicalDisplayNameTests(TestCase):
    def setUp(self):
        from networkviewer.utils import chemical_matching
        self.cm = chemical_matching
        self.cm.register_chemical_spellings([
            "CO2 (CURLTUGMZLYLDI-UHFFFAOYSA-N); co2 (CURLTUGMZLYLDI-UHFFFAOYSA-N); "
            "NAs (Not Found); methane (VNWKTOKETHGBQD-UHFFFAOYSA-N)",
            "CO2 (CURLTUGMZLYLDI-UHFFFAOYSA-N); p-xylene (URLKBWYHVLBVBO-UHFFFAOYSA-N); pH (Not Found)",
        ])

    def tearDown(self):
        self.cm.register_chemical_spellings([])

    def test_published_spelling_wins_over_lower_case(self):
        # A formula with its name in the data is shown after the name.
        self.assertEqual(self.cm.chemical_display_name("co2"), "Carbon dioxide (CO2)")
        self.assertEqual(self.cm.chemical_display_name("nas"), "NAs")

    def test_names_start_with_a_capital(self):
        self.assertEqual(self.cm.chemical_display_name("methane"), "Methane")
        self.assertEqual(self.cm.chemical_display_name("calcium carbonate"), "Calcium carbonate (CaCO3)")
        self.assertEqual(self.cm.chemical_display_name("benzene"), "Benzene")

    def test_locants_and_mixed_case_words_keep_their_lower_case_start(self):
        self.assertEqual(self.cm.chemical_display_name("p-xylene"), "p-xylene")
        self.assertEqual(self.cm.chemical_display_name("ph"), "pH")
        self.assertEqual(self.cm.chemical_display_name("n-alkanes"), "n-alkanes")
        self.assertEqual(self.cm.chemical_display_name("α-hch"), "α-hch")

    def test_agency_names_are_not_chemicals(self):
        entries = self.cm.parse_chemical_cell("EPA (Not Found); epa (Error); benzene (UHOVQNZJYSORNB-UHFFFAOYSA-N)")
        self.assertEqual([name for name, _ in entries], ["benzene"])


class ChemicalGroupTests(TestCase):
    def setUp(self):
        from networkviewer.utils import chemical_groups
        self.cg = chemical_groups

    def groups(self, name):
        return self.cg.chemical_groups(name)

    def test_organic_and_inorganic(self):
        for name in ["methane", "CH4", "benzene", "PFOS", "PCBs", "atrazine", "ethanol",
                     "vinyl chloride", "methylmercury", "acetate", "CCl4"]:
            with self.subTest(name=name):
                self.assertIn(self.cg.ORGANIC, self.groups(name))
                self.assertNotIn(self.cg.INORGANIC, self.groups(name))
        for name in ["CO2", "carbon dioxide", "nitrate", "Fe(III)", "NH4+", "goethite", "ozone",
                     "HgCl2", "mercury", "chlorine dioxide", "SO4(2-)", "α-Fe2O3", "Cu"]:
            with self.subTest(name=name):
                self.assertIn(self.cg.INORGANIC, self.groups(name))
                self.assertNotIn(self.cg.ORGANIC, self.groups(name))

    def test_classes(self):
        self.assertIn(self.cg.PFAS, self.groups("perfluorooctanoic acid"))
        self.assertIn(self.cg.PFAS, self.groups("PFHxS"))
        self.assertIn(self.cg.METALS, self.groups("Hg(II)"))
        self.assertIn(self.cg.METALS, self.groups("methylmercury"))
        self.assertNotIn(self.cg.METALS, self.groups("NaCl"))
        self.assertNotIn(self.cg.METALS, self.groups("PFCAs"))
        self.assertIn(self.cg.FLAME_RETARDANTS, self.groups("BDE-47"))
        self.assertIn(self.cg.HYDROCARBONS, self.groups("benzo[a]pyrene"))
        self.assertIn(self.cg.PESTICIDES, self.groups("chlorpyrifos"))
        self.assertIn(self.cg.PHARMACEUTICALS, self.groups("17β-estradiol"))
        self.assertIn(self.cg.PLASTICS, self.groups("polystyrene"))
        self.assertIn(self.cg.AIR, self.groups("NO2"))
        self.assertIn(self.cg.NUTRIENTS, self.groups("phosphate"))
        self.assertIn(self.cg.DBPS, self.groups("trihalomethanes"))
        self.assertNotIn(self.cg.HALOGENATED, self.groups("chlorine dioxide"))

    def test_cobalt_is_not_carbon_monoxide(self):
        self.assertNotIn(self.cg.AIR, self.groups("Co"))
        self.assertIn(self.cg.AIR, self.groups("CO"))

    def test_unrecognised_names_are_only_in_all(self):
        self.assertEqual(self.groups("Degussa"), frozenset())
        self.assertTrue(self.cg.in_group("Degussa", "All"))
        self.assertFalse(self.cg.in_group("Degussa", "Organic"))
        self.assertFalse(self.cg.in_group("EPA", "All"))

    def test_group_names_resolve_from_slugs(self):
        self.assertEqual(self.cg.resolve_group("organic"), self.cg.ORGANIC)
        self.assertEqual(self.cg.resolve_group("metals_and_metalloids"), self.cg.METALS)
        self.assertEqual(self.cg.resolve_group("nonsense"), self.cg.ALL)
        self.assertEqual(self.cg.group_slug(self.cg.NUTRIENTS), "nutrients_nitrogen_and_phosphorus")


class FunderFamilyTests(TestCase):
    def test_hand_placed_funders_keep_their_family(self):
        from .utils.funder_families import funder_family
        self.assertEqual(funder_family('Shell', 'Company'), 'co-oil-gas')
        self.assertEqual(funder_family('Health Effects Institute', 'Industry Nonprofit'), 'inp-research')
        self.assertEqual(funder_family('Deutsche Forschungsgemeinschaft', 'Foundation'), 'fdn-research')

    def test_rules_place_other_funders_within_their_type(self):
        from .utils.funder_families import funder_family
        self.assertEqual(funder_family('Natural Science Foundation of Hubei Province', 'Government'), 'gov-china-regional')
        self.assertEqual(funder_family('Petrobras', 'Company'), 'co-oil-gas')
        self.assertEqual(funder_family('Solvay', 'Company'), 'co-chemicals')
        self.assertEqual(funder_family('Sydney Water Corporation', 'Company'), 'co-utilities-water')
        self.assertEqual(funder_family('Portland Cement Association', 'Industry Nonprofit'), 'inp-associations')
        self.assertEqual(funder_family('Some Family Foundation', 'Foundation'), 'fdn-philanthropy')
        self.assertEqual(funder_family('Some Agency', 'Government'), 'gov-other')
        self.assertIsNone(funder_family('Mystery', 'Unknown'))

    def test_hand_placement_never_overrides_the_type(self):
        from .utils.funder_families import funder_family
        # A name placed among companies but classified otherwise follows its type.
        self.assertEqual(funder_family('Shell', 'Foundation'), 'fdn-philanthropy')

    def test_every_family_has_a_slot_and_a_type_colour(self):
        from .utils.funder_families import FAMILIES, FAMILY_MEMBERS
        slots = [family[3] for family in FAMILIES]
        self.assertEqual(len(slots), len(set(slots)))
        self.assertEqual(sorted(position for kind, position in slots if kind == 'group'), list(range(1, 19)))
        ids = {family[0] for family in FAMILIES}
        self.assertTrue(set(FAMILY_MEMBERS) <= ids)

    def test_build_ranks_members_and_keeps_shown_symbols_unique(self):
        from .utils.funder_families import build_funder_families
        families = build_funder_families([
            ('Shell', 30, 'Company'), ('Chevron', 23, 'Company'), ('National Science Foundation', 2445, 'Government'),
            ('Acme Oil', 3, 'Company'), ('Acme Oil Gas', 2, 'Company'),
        ])
        oil = next(family for family in families if family['id'] == 'co-oil-gas')
        self.assertEqual([m['name'] for m in oil['members']], ['Shell', 'Chevron', 'Acme Oil', 'Acme Oil Gas'])
        self.assertEqual([m['rank'] for m in oil['members']], [2, 3, 4, 5])
        self.assertEqual(oil['studies'], 58)
        symbols = [m['symbol'] for family in families for m in family['members'][:family['size']]]
        self.assertEqual(len(symbols), len({s.casefold() for s in symbols}))

    def test_symbols(self):
        from .utils.funder_families import funder_symbol
        self.assertEqual(funder_symbol('National Science Foundation'), 'NSF')
        self.assertEqual(funder_symbol('Agência Nacional (ANP)'), 'ANP')
        self.assertEqual(funder_symbol('Water Research Foundation'), 'WRF')
        self.assertEqual(funder_symbol('Petrobras'), 'Pe')


class FunderFamiliesAPITests(TestCase):
    def test_families_endpoint_shows_slot_sized_families_and_full_family(self):
        from django.test import Client
        from .api_views import FunderFamiliesAPI
        FunderFamiliesAPI._cached = (3, [{
            'id': 'co-oil-gas', 'name': 'Oil and gas', 'type': 'Company', 'slot': 'group', 'position': 8,
            'size': 1, 'funders': 2, 'studies': 53,
            'members': [{'name': 'Shell', 'studies': 30, 'rank': 1, 'symbol': 'Sh'},
                        {'name': 'Chevron', 'studies': 23, 'rank': 2, 'symbol': 'Cv'}],
        }])
        try:
            client = Client()
            data = client.get('/api/funder-families/').json()
            self.assertEqual(data['total_funders'], 3)
            self.assertEqual([m['name'] for m in data['families'][0]['members']], ['Shell'])
            data = client.get('/api/funder-families/?family=co-oil-gas').json()
            self.assertEqual(len(data['family']['members']), 2)
            self.assertEqual(client.get('/api/funder-families/?family=nope').status_code, 404)
        finally:
            FunderFamiliesAPI._cached = None


class FundingInsightsTests(TestCase):
    def test_counts_studies_once_and_splits_industry_types(self):
        from .utils.funding_insights import compute_funding_insights
        classifications = {
            'Shell': 'Company', 'EPRI': 'Industry Nonprofit', 'NSF': 'Government',
        }
        data = compute_funding_insights(
            ['Shell; Shell; NSF', 'EPRI; Shell', 'NSF', '', 'not found'],
            [2015, 2016, 2016, 2016, 2016],
            ['benzo[a]pyrene', 'lead; mercury', 'lead', 'lead', 'lead'],
            classifications,
        )
        self.assertEqual(data['totals']['funded'], 3)
        self.assertEqual(data['totals']['corporate'], 2)
        self.assertEqual(data['totals']['industryBacked'], 1)
        self.assertEqual(data['totals']['industry'], 2)
        self.assertEqual([row['year'] for row in data['years']], [2015, 2016])
        self.assertEqual(data['years'][1]['funded'], 2)
        shell = data['topIndustryFunders'][0]
        self.assertEqual((shell['name'], shell['studies'], shell['years']), ('Shell', 2, {'2015': 1, '2016': 1}))
        self.assertEqual(shell['classes']['Metals and metalloids'], 1)
        metals = next(row for row in data['chemicalClasses'] if row['name'] == 'Metals and metalloids')
        self.assertEqual((metals['government'], metals['industry']), (1, 1))
        self.assertEqual(metals['industryShare'], 50.0)

    def test_industry_ties_within_each_chemical_class(self):
        from .utils.funding_insights import compute_funding_insights
        classifications = {'Shell': 'Company', 'NSF': 'Government'}
        data = compute_funding_insights(
            ['NSF', 'NSF', 'Shell', '', '', 'Shell'],
            [2015, 2015, 2015, 2005, 2005, 2016],
            ['lead', 'lead; benzo[a]pyrene', 'benzo[a]pyrene', 'lead', 'lead', 'not a chemical'],
            classifications,
            tie_groups=['neither', 'authored', 'funded', 'authored', 'neither', 'both'],
        )
        # Studies without funding data count too; the study with no class does not.
        self.assertEqual((data['totals']['classStudies'], data['totals']['classStudiesTied']), (5, 3))
        metals = next(row for row in data['chemicalClasses'] if row['name'] == 'Metals and metalloids')
        self.assertEqual((metals['studies'], metals['tieAuthored'], metals['tieFunded'], metals['tieBoth']), (4, 2, 0, 0))
        pahs = next(row for row in data['chemicalClasses'] if row['name'] == 'Petroleum hydrocarbons and PAHs')
        self.assertEqual((pahs['studies'], pahs['tieAuthored'], pahs['tieFunded']), (2, 1, 1))

    def test_country_ties_count_each_author_country_once(self):
        from .utils.funding_insights import compute_country_ties
        data = compute_country_ties(
            [['Japan', 'Korea'], ['Japan', 'Japan'], ['South Korea'], [], ['Peru']],
            ['authored', 'funded', 'neither', 'both', 'both'],
            min_studies=2,
        )
        self.assertEqual(data['totals'], {'studies': 5, 'withCountry': 4, 'withCountryTied': 3})
        rows = {row['name']: row for row in data['countries']}
        self.assertEqual(set(rows), {'Japan', 'South Korea'})
        self.assertEqual((rows['Japan']['studies'], rows['Japan']['tieAuthored'], rows['Japan']['tieFunded']), (2, 1, 1))
        self.assertEqual((rows['South Korea']['studies'], rows['South Korea']['tieAuthored']), (2, 1))

    def test_no_tie_fields_without_tie_groups(self):
        from .utils.funding_insights import compute_funding_insights
        data = compute_funding_insights(['NSF'], [2015], ['lead'], {'NSF': 'Government'})
        self.assertNotIn('classStudies', data['totals'])
        self.assertNotIn('studies', data['chemicalClasses'][0])


class IndustryAffiliationTests(TestCase):
    def setUp(self):
        from networkviewer.utils import industry_affiliations
        self.ia = industry_affiliations

    def test_known_companies_and_industry_backed_bodies(self):
        self.assertEqual(self.ia.classify_unit('The Dow Chemical Company, Midland, Michigan 48674'),
                         ('Dow', 'Company', 'co-chemicals'))
        self.assertEqual(self.ia.classify_unit('Health Effects Institute, Boston, Massachusetts')[:2],
                         ('Health Effects Institute', 'Industry Nonprofit'))
        self.assertEqual(self.ia.classify_unit('Shell Global Solutions International B.V., Amsterdam')[0], 'Shell')

    def test_legal_form_finds_other_companies(self):
        self.assertEqual(self.ia.classify_unit('Exponent, Inc., Menlo Park, California')[0], 'Exponent')
        self.assertEqual(self.ia.classify_unit('Aerosol Dynamics Inc., Berkeley, California 94710'),
                         ('Aerosol Dynamics Inc', 'Company', None))
        self.assertEqual(self.ia.classify_unit('Guangzhou Hexin Instrument Co., Ltd., Guangzhou 510530, China')[0],
                         'Guangzhou Hexin Instrument Co., Ltd')

    def test_public_bodies_universities_and_addresses_are_not_industry(self):
        for unit in [
            'BP Institute, University of Cambridge, Cambridge CB3 0EZ',
            'Forschungszentrum Jülich GmbH, 52425 Jülich, Germany',
            'National Institute of Water and Atmospheric Research Ltd, Hamilton, New Zealand',
            'Groningen 9747 AG, The Netherlands',
            "Institut National de l'Environnement Industriel et des Risques, BP 2, Verneuil",
            'Department of Chemistry, University of Alberta, Edmonton, AB, Canada',
            'Cary Institute of Ecosystem Studies, Box AB, Millbrook, New York 12545',
            'Korea Electric Power Research Institute, Daejon',  # KEPCO, not EPRI
        ]:
            hit = self.ia.classify_unit(unit)
            self.assertTrue(hit is None or hit[0] == 'KEPCO', (unit, hit))

    def test_units_split_at_addresses_and_and(self):
        entry = ('Department of Chemistry, University of X, Oslo 0316, Norway, '
                 'Shell Global Solutions, Amsterdam, and Exponent, Inc., Boulder')
        names = [hit[0] for hit in self.ia.entry_organisations(entry)]
        self.assertEqual(names, ['Shell', 'Exponent'])

    def test_study_ties_authors_only_when_entries_differ(self):
        per_author = self.ia.study_industry_affiliations(
            ['Smith, Ann', 'Lee, Bo'],
            'Dept. of Chemistry, Stockholm University, Sweden | 3M Company, St. Paul, Minnesota',
        )
        self.assertTrue(per_author['per_author'])
        self.assertEqual(per_author['organisations'][0]['name'], '3M')
        self.assertEqual(per_author['organisations'][0]['authors'], ['Lee, Bo'])
        self.assertEqual(per_author['authors_with_industry'], 1)

        combined = 'Dept. of Chemistry, Stockholm University, Sweden, and 3M Company, St. Paul, Minnesota'
        shared = self.ia.study_industry_affiliations(['Smith, Ann', 'Lee, Bo'], f'{combined} | {combined}')
        self.assertFalse(shared['per_author'])
        self.assertEqual(shared['organisations'][0]['authors'], [])
        self.assertIsNone(shared['authors_with_industry'])


class IndustryTiesTests(TestCase):
    def test_groups_summary_and_funder_organisation(self):
        from networkviewer.utils.industry_ties import IndustryTies

        main = pd.DataFrame({
            'Title': ['A', 'B', 'C', 'D'],
            'DOI': ['1', '2', '3', '4'],
            'URL': ['', '', '', ''],
            'Year': [2020, 2021, 2021, 2022],
            'Authors': ['Smith, Ann, Lee, Bo'] * 4,
            'Affiliations': [
                'Stockholm University, Sweden | The Dow Chemical Company, Midland, Michigan',
                'Stockholm University, Sweden | Stockholm University, Sweden',
                'Stockholm University, Sweden | Exponent, Inc., Boulder, Colorado',
                'Stockholm University, Sweden | Stockholm University, Sweden',
            ],
            'Funding Sources': ['Dow Chemical Company', 'Dow Chemical Company', 'National Science Foundation', ''],
        })
        classifications = {'Dow Chemical Company': 'Company', 'National Science Foundation': 'Government'}
        ties = IndustryTies(main, classifications)
        self.assertEqual(ties.groups, ['both', 'funded', 'authored', 'neither'])

        summary = ties.summary(range(4))
        self.assertEqual(summary['groups'], {'both': 1, 'funded': 1, 'authored': 1, 'neither': 1})
        self.assertEqual([study['title'] for study in summary['authored_studies']], ['C', 'A'])
        self.assertEqual(summary['authored_studies'][1]['organisations'][0]['authors'], ['Lee, Bo'])
        self.assertEqual([row['year'] for row in ties.by_year()], [2020, 2021, 2022])

        self.assertEqual(ties.organisation_for_funder('Dow Chemical Company'), 'Dow')
        dow = ties.organisation_authors('Dow', funder_positions=[0, 1])
        self.assertEqual((dow['studies'], dow['also_funded_by_it'], dow['no_industry_funder']), (1, 1, 0))
        self.assertEqual((summary['authored_only_with_funding_data'], summary['authored_only_without_funding_data']), (1, 0))
        self.assertIsNone(ties.organisation_for_funder('National Science Foundation'))


class StudyListTests(TestCase):
    """utils/study_list.py: the studies behind a search, filtered by industry tie, as rows and CSV."""

    def test_filters_rows_and_csv(self):
        import csv
        import io
        from networkviewer.utils import study_list
        from networkviewer.utils.industry_ties import IndustryTies

        main = pd.DataFrame({
            'Title': ['A', 'B', 'C', 'D'],
            'DOI': ['10.1/a', 'https://doi.org/10.1/b', '', '10.1/d'],
            'URL': ['', '', 'https://example.org/c', ''],
            'Year': [2020, 2021, 2021, 2022],
            'Journal': ['ES&T'] * 4,
            'Abstract': ['First abstract.', '', '', ''],
            'Authors': ['Smith, Ann, Lee, Bo'] * 4,
            'Affiliations': [
                'Stockholm University, Sweden | The Dow Chemical Company, Midland, Michigan',
                'Stockholm University, Sweden | Stockholm University, Sweden',
                'Stockholm University, Sweden | Exponent, Inc., Boulder, Colorado',
                'Stockholm University, Sweden | Stockholm University, Sweden',
            ],
            'Funding Sources': ['Dow Chemical Company', 'Dow Chemical Company', 'National Science Foundation', ''],
        })
        ties = IndustryTies(main, {'Dow Chemical Company': 'Company', 'National Science Foundation': 'Government'})
        positions = [0, 1, 2, 3, 1]
        self.assertEqual(study_list.select(positions, ties.groups, ties.years, 'any'), [1, 2, 0])
        self.assertEqual(study_list.select(positions, ties.groups, ties.years, 'authored', 'oldest'), [0, 2])
        self.assertEqual(study_list.select(positions, ties.groups, ties.years, 'none'), [3])
        counts = study_list.tie_counts(positions, ties.groups)
        self.assertEqual((counts['all'], counts['any'], counts['funded'], counts['both']), (4, 3, 2, 1))

        rows = [study_list.study_row(main, ties, p, with_abstract=True) for p in (0, 1, 2)]
        self.assertEqual([r['link'] for r in rows], ['https://doi.org/10.1/a', 'https://doi.org/10.1/b', 'https://example.org/c'])
        self.assertEqual(rows[0]['tie'], 'both')
        self.assertEqual(rows[0]['authors_with_industry'], ['Lee, Bo'])
        self.assertEqual(rows[0]['organisations'][0]['name'], 'Dow')
        table = list(csv.DictReader(io.StringIO(study_list.to_csv(rows).lstrip('\ufeff'))))
        self.assertEqual(table[0]['Industry funders'], 'Dow Chemical Company')
        self.assertEqual(table[0]['Abstract'], 'First abstract.')
        self.assertEqual(table[2]['Industry tie'], 'Industry-affiliated author')
        self.assertEqual(study_list.file_name('chemical', 'Glyphosate', 'any'), 'glyphosate-studies-industry-tied.csv')

    def test_api_rejects_bad_kind(self):
        from rest_framework.test import APIRequestFactory
        from networkviewer import api_views

        response = api_views.StudiesAPI.as_view()(APIRequestFactory().get('/api/studies/', {'kind': 'x', 'name': 'y'}))
        self.assertEqual(response.status_code, 400)


class ChemicalClassTests(TestCase):
    def setUp(self):
        from networkviewer.utils import chemical_classes
        self.cc = chemical_classes

    def test_class_names_are_recognised(self):
        self.assertEqual(self.cc.class_for_term("Siloxane").key, "siloxanes")
        self.assertEqual(self.cc.class_for_term(" PFAS ").key, "pfas")
        self.assertEqual(self.cc.class_for_term("phthalates").key, "phthalates")
        self.assertIsNone(self.cc.class_for_term("decamethylcyclopentasiloxane"))
        self.assertIsNone(self.cc.class_for_term("benzene"))

    def test_members(self):
        siloxanes = self.cc.class_for_term("siloxane")
        for name in ["D4", "D5", "D6", "decamethylcyclopentasiloxane", "PDMS"]:
            with self.subTest(name=name):
                self.assertTrue(self.cc.is_member(siloxanes, name))
        self.assertFalse(self.cc.is_member(siloxanes, "siloxanes"))
        self.assertFalse(self.cc.is_member(siloxanes, "silica"))
        phthalates = self.cc.class_for_term("phthalates")
        self.assertTrue(self.cc.is_member(phthalates, "DEHP"))
        self.assertFalse(self.cc.is_member(phthalates, "polyethylene terephthalate"))
        self.assertTrue(self.cc.is_member(self.cc.class_for_term("PCBs"), "PCB-153"))
        self.assertTrue(self.cc.is_member(self.cc.class_for_term("pyrethroids"), "permethrin"))

    def test_class_search_returns_members_not_one_structure(self):
        from unittest.mock import patch
        from rest_framework.test import APIRequestFactory
        from networkviewer import api_views

        factory = APIRequestFactory()
        connections = {"Funding Sources": ["NSF [Government] (2)"], "Chemicals in this class": ["D5 (3)"]}
        with patch.object(api_views, "show_chem_class_connections", return_value=connections), \
             patch.object(api_views, "chemical_class_members", return_value=["D5 (3)"]):
            request = factory.post("/api/chemicals/?mode=connections", {"chemical": "siloxane"}, format="json")
            response = api_views.ChemicalSearchAPI.as_view()(request)
        self.assertTrue(response.data["success"])
        self.assertEqual(response.data["chemical"], "Siloxanes")
        self.assertIsNone(response.data["inchikey"])
        self.assertIsNone(response.data["image_url"])
        self.assertEqual(response.data["chemical_class"]["member_count"], 1)
        self.assertEqual(response.data["connections"], connections)
        self.assertIn("D5", " ".join(response.data["chemical_class"]["examples"]))
        self.assertGreater(len(response.data["description"]), 200)


class DisambiguationDescriptionTests(TestCase):
    def test_disambiguation_stub_is_dropped(self):
        from networkviewer.network_functions import is_disambiguation_text
        self.assertTrue(is_disambiguation_text("PAHS may refer to:"))
        self.assertTrue(is_disambiguation_text("CPS may refer to: Chlorinated paraffins"))
        self.assertFalse(is_disambiguation_text("Benzene is an organic chemical compound."))
        self.assertFalse(is_disambiguation_text(None))

    def test_every_class_has_description_and_examples(self):
        from networkviewer.utils.chemical_classes import CHEMICAL_CLASSES, is_member
        for cls in CHEMICAL_CLASSES:
            self.assertGreater(len(cls.description), 150, cls.key)
            self.assertGreaterEqual(len(cls.examples), 3, cls.key)


class ClassLabelLookupTests(TestCase):
    def test_label_and_term_both_find_class(self):
        from networkviewer.utils.chemical_classes import class_for_label_or_term
        self.assertEqual(class_for_label_or_term("PAHs (polycyclic aromatic hydrocarbons)").key, "pahs")
        self.assertEqual(class_for_label_or_term("PAHs").key, "pahs")
        self.assertEqual(class_for_label_or_term("Polycyclic aromatic hydrocarbons (PAHs)").key, "pahs")
        self.assertIsNone(class_for_label_or_term("Pyrene"))


class FunderSearchTests(TestCase):
    """Funder search resolves merged names and aliases and suggests real funders."""

    def setUp(self):
        from collections import Counter
        from networkviewer.utils.search_helpers import build_normalized_lookup
        self.names = [
            'BASF', 'National Natural Science Foundation of China', 'Natural Science Foundation of Ningbo',
            'Major Program of National Natural Science Foundation of China', 'Bayer', 'FMC Corporation',
            'Waters Corporation',
        ]
        self.lookup = build_normalized_lookup(self.names)
        self.counts = Counter({'National Natural Science Foundation of China': 900, 'BASF': 9, 'Bayer': 7,
                               'Major Program of National Natural Science Foundation of China': 20})

    def test_resolves_merged_names_and_profile_aliases(self):
        from networkviewer.utils.funder_search import resolve_funder_name
        self.assertEqual(resolve_funder_name(' basf ', self.lookup), 'BASF')
        self.assertEqual(resolve_funder_name('Monsanto', self.lookup), 'Bayer')
        self.assertEqual(resolve_funder_name('Unknown Funder X', self.lookup), 'Unknown Funder X')

    def test_suggestions_contain_the_words_typed_ranked_by_studies(self):
        from networkviewer.utils.funder_search import suggest_funders
        suggestions = suggest_funders('Natural Science Foundation of China', self.lookup, self.counts)
        self.assertEqual(suggestions[0], 'National Natural Science Foundation of China')
        self.assertNotIn('Natural Science Foundation of Ningbo', suggestions)
        suggestions = suggest_funders('BASF Corp', self.lookup, self.counts)
        self.assertEqual(suggestions, ['BASF'])


class ChemicalProfileTests(TestCase):
    """Facts panel and own summaries for chemicals (no Wikipedia)."""

    def setUp(self):
        from networkviewer.utils import chemical_profiles as cp
        self.cp = cp
        cp.reset_cache()
        cp._identifiers = {
            'IISBACLAFKSPIT-UHFFFAOYSA-N': {
                'cid': 6623, 'formula': 'C15H16O2', 'molecular_weight': 228.29,
                'smiles': 'CC(C)(C1=CC=C(C=C1)O)C2=CC=C(C=C2)O', 'cas': '80-05-7',
                'dtxsid': 'DTXSID7020182',
            },
            'QSHDDOUJBYECFT-UHFFFAOYSA-N': {'cid': 23931, 'formula': 'Hg', 'smiles': '[Hg]', 'cas': '7439-97-6'},
            'CBENFWSGALASAD-UHFFFAOYSA-N': {'cid': 24823, 'formula': 'O3', 'smiles': '[O-][O+]=O'},
            'VYPSYNLAJGMNEJ-UHFFFAOYSA-N': {'cid': 24261, 'formula': 'O2Si', 'smiles': 'O=[Si]=O', 'cas': '7631-86-9'},
            'NAPHTHENICXXXXX-UHFFFAOYSA-N': {'cid': 1, 'formula': 'C10H18O2', 'smiles': 'CCC1CCC(C1)CCC(=O)O'},
        }
        cp._runtime_cache = {}
        cp._summaries = cp.load_summaries()

    def tearDown(self):
        self.cp.reset_cache()

    def test_molecule_gets_smiles_facts_and_record_links(self):
        p = self.cp.chemical_profile('Bisphenol a', 'IISBACLAFKSPIT-UHFFFAOYSA-N', allow_network=False)
        self.assertEqual(p['structure'], 'molecule')
        self.assertTrue(p['smiles'])
        self.assertEqual(p['cas'], '80-05-7')
        urls = [link['url'] for link in p['links']]
        self.assertIn('https://pubchem.ncbi.nlm.nih.gov/compound/6623', urls)
        self.assertIn('https://comptox.epa.gov/dashboard/chemical/details/DTXSID7020182', urls)
        # Written summary, with its 'auto' sources resolved to these records.
        self.assertTrue(p['summary'])
        self.assertNotIn('wikipedia', json.dumps(p).lower())
        source_urls = [s['url'] for s in p['summary_sources']]
        self.assertIn('https://pubchem.ncbi.nlm.nih.gov/compound/6623', source_urls)

    def test_mixture_shows_no_single_structure_or_identifiers(self):
        p = self.cp.chemical_profile('Naphthenic acids', 'NAPHTHENICXXXXX-UHFFFAOYSA-N', allow_network=False)
        self.assertEqual(p['structure'], 'mixture')
        self.assertIsNone(p['smiles'])
        self.assertIsNone(p['formula'])
        self.assertTrue(p['structure_note'])

    def test_group_words_and_polymers(self):
        self.assertEqual(self.cp.name_structure_kind('Aldehydes'), 'group')
        self.assertEqual(self.cp.name_structure_kind('Estrogens'), 'group')
        self.assertEqual(self.cp.name_structure_kind('Polystyrene'), 'polymer')
        self.assertEqual(self.cp.name_structure_kind('Microplastics'), 'polymer')
        self.assertIsNone(self.cp.name_structure_kind('Benzene'))

    def test_more_group_words_and_materials(self):
        for word in ('Sugar', 'Ester', 'Sterol', 'Flavonols', 'Saponins', 'Cannabinoid', 'Glucosides'):
            self.assertEqual(self.cp.name_structure_kind(word), 'group', word)
        self.assertEqual(self.cp.name_structure_kind('g-C3N4'), 'polymer')

    def test_mineral_keeps_facts_but_is_not_drawn(self):
        p = self.cp.chemical_profile('Quartz', 'VYPSYNLAJGMNEJ-UHFFFAOYSA-N', allow_network=False)
        self.assertEqual(p['structure'], 'mineral')
        self.assertIsNone(p['smiles'])
        self.assertEqual(p['formula'], 'O2Si')

    def test_elements_are_formula_small_nonmetal_molecules_are_drawn(self):
        hg = self.cp.chemical_profile('Mercury', 'QSHDDOUJBYECFT-UHFFFAOYSA-N', allow_network=False)
        self.assertEqual(hg['structure'], 'formula')
        self.assertIsNone(hg['smiles'])
        o3 = self.cp.chemical_profile('Ozone', 'CBENFWSGALASAD-UHFFFAOYSA-N', allow_network=False)
        self.assertEqual(o3['structure'], 'molecule')

    def test_cas_and_dtxsid_picked_from_synonyms(self):
        syn = ['bisphenol A', '80-05-7', '80-05-8', 'DTXSID7020182']
        self.assertEqual(self.cp.pick_cas(syn), '80-05-7')
        self.assertIsNone(self.cp.pick_cas(['80-05-8']))  # wrong check digit
        self.assertEqual(self.cp.pick_dtxsid(syn), 'DTXSID7020182')

    def test_unknown_key_without_network_gives_search_links(self):
        p = self.cp.chemical_profile('Something', 'ZZZZZZZZZZZZZZ-UHFFFAOYSA-N', allow_network=False)
        self.assertIsNone(p['cid'])
        self.assertTrue(any('pubchem' in link['url'] for link in p['links']))
        self.assertEqual(p['summary_sources'], [])


class WrongKeyTests(TestCase):
    def test_wrong_pubchem_matches_are_corrected_or_dropped(self):
        from networkviewer.utils.chemical_matching import _parse_entries
        self.assertEqual(_parse_entries('Arg (FYHXNYLLNIKZMR-UHFFFAOYSA-N)'),
                         [('arg', 'ODKSFYDXXFIFQN-BYPYZUCNSA-N')])
        self.assertEqual(_parse_entries('g-C3N4 (LELOWRISYMNNSU-UHFFFAOYSA-N)'), [('g-c3n4', None)])

    def test_methods_and_substituents_are_not_chemicals(self):
        from networkviewer.utils.chemical_groups import is_non_chemical
        for name in ('BET', 'LCA', 'cyclone', 'COOH', 'CH3', '31P'):
            self.assertTrue(is_non_chemical(name), name)
        self.assertFalse(is_non_chemical('Glycine'))


class GenericChemicalTests(TestCase):
    def test_element_labels_with_symbols_are_generic(self):
        from networkviewer.utils.chemical_matching import is_generic_chemical
        for label in ('Carbon (C)', 'Oxygen (O)', 'Hydrogen (H)', 'CO', 'carbon'):
            self.assertTrue(is_generic_chemical(label), label)
        for label in ('Carbon monoxide (CO)', 'Benzene', 'Perfluorooctanoic acid (PFOA)'):
            self.assertFalse(is_generic_chemical(label), label)


class ChemicalSummariesFileTests(TestCase):
    def test_every_summary_is_sourced_and_keys_are_unique(self):
        from networkviewer.utils.chemical_profiles import SUMMARIES_FILE
        with open(SUMMARIES_FILE, encoding='utf-8') as f:
            data = json.load(f)
        seen = set()
        for entry in data['summaries']:
            self.assertTrue(entry['summary'].strip(), entry['name'])
            self.assertNotIn('wikipedia', entry['summary'].lower())
            self.assertTrue(entry['sources'], f"{entry['name']} needs a source")
            urls = [s.get('url') for s in entry['sources'] if s.get('url')]
            for s in entry['sources']:
                self.assertTrue(s.get('url') or s.get('auto') in {'pubchem', 'comptox'}, s)
            for url in urls:
                self.assertTrue(url.startswith('https://'), url)
                self.assertNotIn('wikipedia.org', url)
            for key in entry['inchikeys']:
                self.assertRegex(key, r'^[A-Z]{14}-[A-Z]{10}-[A-Z]$')
                self.assertNotIn(key, seen, f'{key} has two summaries')
                seen.add(key)


class TextRepairTests(TestCase):
    """Accents and encoding damage in names (utils/text_repair.py)."""

    def test_decomposed_accents_are_composed(self):
        from networkviewer.utils.text_repair import repair_text
        self.assertEqual(repair_text('Sa\u0303o Paulo'), 'São Paulo')
        self.assertEqual(repair_text('Jose\u0301'), 'José')
        self.assertEqual(repair_text('Qu\u0131\u0301mica'), 'Química')

    def test_mojibake_is_undone(self):
        from networkviewer.utils.text_repair import repair_text
        self.assertEqual(
            repair_text('FundaÃ§Ã£o de Amparo Ã Pesquisa do Estado de SÃ£o Paulo'),
            'Fundação de Amparo à Pesquisa do Estado de São Paulo',
        )
        self.assertEqual(
            repair_text('CouncilÂ ofÂ Scientific and Industrial Research, India'),
            'Council of Scientific and Industrial Research, India',
        )
        self.assertEqual(repair_text('SecretarÃa de EnergÃa'), 'Secretaría de Energía')
        self.assertEqual(repair_text('Istanbul Ã?niversitesi'), 'Istanbul Üniversitesi')

    def test_clean_text_is_unchanged(self):
        from networkviewer.utils.text_repair import repair_text
        for text in ('Müller, Jürgen', 'Université de Montréal', '"Lucian Blaga" University', ''):
            self.assertEqual(repair_text(text), text)
        self.assertIsNone(repair_text(None))


class NonChemicalNameTests(TestCase):
    def test_companies_and_crop_events_are_not_chemicals(self):
        from networkviewer.utils.chemical_groups import is_non_chemical
        for name in ('Monsanto Co', 'MON 87427', 'NK603', 'DAS-40278-9', 'mon-89034'):
            self.assertTrue(is_non_chemical(name), name)
        for name in ('monensin', 'glyphosate', 'NK-1'):
            self.assertFalse(is_non_chemical(name), name)


class NonChemicalRoundTwoTests(TestCase):
    """Single letters, substituents, study acronyms, congeners, amino-acid codes, cited authors."""

    def test_single_letters_and_substituents_are_not_chemicals(self):
        from networkviewer.utils.chemical_groups import is_non_chemical
        for name in ('N', 'H', 'π', 'methyl', '4-hydroxybenzyl', 'hydroxybenzyl'):
            self.assertTrue(is_non_chemical(name), name)
        for name in ('hydroxyl', 'carbaryl', 'biphenyl', 'nitrogen', 'PCB-153'):
            self.assertFalse(is_non_chemical(name), name)

    def test_acronym_defined_in_the_abstract_merges_in_that_study(self):
        from networkviewer.utils.study_acronyms import merge_cell
        cell = ('4-qm (not found); 4-quinone methide (not found); n(4-hydroxybenzyl)valine (not found); '
                '4-ohbn-val (not found); 4-ohbnval (not found); valine (kzsnjwfqevhdmf-bypyzucnsa-n)')
        abstract = ('adducts form N(4-hydroxybenzyl)valine (4-OHBn-Val) from 4-quinone methide (4-QM) and '
                    'valine (Val).')
        merged = merge_cell(cell, abstract, known={})
        names = [item.split(' (')[0] for item in merged.split('; ')]
        self.assertEqual(names, ['4-quinone methide', 'n(4-hydroxybenzyl)valine', 'valine'])
        # Nothing changes without a definition.
        self.assertIs(merge_cell(cell, 'no brackets here', known={}), cell)

    def test_acronym_looked_up_as_another_compound_is_kept(self):
        from networkviewer.utils.study_acronyms import merge_cell
        cell = 'no (qjgqumvdzzsdjx-uhfffaoysa-n); nitric oxide (mwuxsheqnsxzye-uhfffaoysa-n)'
        self.assertEqual(merge_cell(cell, 'nitric oxide (NO) was measured', known={}), cell)

    def test_congener_spellings(self):
        from networkviewer.utils.chemical_synonyms import congener_id
        for name in ('pcb153', 'pcb-153', 'pcb 153', 'cb-153', 'polychlorinated biphenyl-153',
                     'chlorinated biphenyl 153'):
            self.assertEqual(congener_id(name), 'pcb-153', name)
        self.assertEqual(congener_id('bde47'), 'bde-47')
        self.assertEqual(congener_id('polybrominated biphenyl 153'), 'pbb-153')
        self.assertIsNone(congener_id('pcb-999'))
        self.assertIsNone(congener_id('pcbs'))

    def test_congeners_and_amino_acid_codes_merge(self):
        from networkviewer.utils.chemical_synonyms import build_synonyms
        key = 'MVWHGTYKUMDIHL-UHFFFAOYSA-N'
        val = 'KZSNJWFQEVHDMF-BYPYZUCNSA-N'
        counts = {
            ('pcb-153', key): 5, ('pcb153', None): 2, ('polychlorinated biphenyl-153', None): 1,
            ('val', val): 4, ('valine', val): 2,
        }
        name_map, _ = build_synonyms(counts)
        self.assertEqual(name_map['pcb153'], ('pcb-153', key))
        self.assertEqual(name_map['polychlorinated biphenyl-153'], ('pcb-153', key))
        self.assertEqual(name_map['val'][0], 'valine')

    def test_cited_authors_with_one_initial(self):
        import importlib.util
        from pathlib import Path
        path = Path(__file__).resolve().parent.parent / 'scripts' / 'find_non_chemicals.py'
        spec = importlib.util.spec_from_file_location('find_non_chemicals', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        words = {'vitamin', 'ochratoxin'}
        self.assertEqual(module.is_author_one_initial('Ballester F', set(), words), 'strong')
        self.assertEqual(module.is_author_one_initial('Fernández-Somoano A', set(), words), 'strong')
        self.assertIsNone(module.is_author_one_initial('Vitamin D', set(), words))
        self.assertIsNone(module.is_author_one_initial('DNase I', set(), words))
        self.assertEqual(module.is_author_one_initial('Asperporonin A', set(), words), 'weak')
        self.assertEqual(module.reason('Gynecol 189(5)', set(), words, set()), 'citation or web page text')
        self.assertEqual(module.reason('–411', set(), words, set()), 'number or punctuation')


class ParentCompanyMergeTests(TestCase):
    def test_petrochina_and_cnooc_go_to_their_parents(self):
        from networkviewer.utils.funder_aliases import canonical_funder as canonical_funder_name
        self.assertEqual(canonical_funder_name('PetroChina Company Limited'), 'China National Petroleum Corporation')
        self.assertEqual(canonical_funder_name('PetroChina'), 'China National Petroleum Corporation')
        self.assertEqual(canonical_funder_name('CNOOC'), 'China National Offshore Oil Corporation')
        self.assertEqual(canonical_funder_name('PetroChina Innovation Foundation'), 'PetroChina Innovation Foundation')


class ForeignFunderNameRuleTests(TestCase):
    def test_names_in_other_languages(self):
        from networkviewer.utils.funder_rules import classify_by_name
        cases = {
            'Uniwersytet Warszawski': 'University',
            'Jyväskylän Yliopisto': 'University',
            'Kementerian Pendidikan Malaysia': 'Government',
            'Regione Toscana': 'Government',
            'Consejería de Salud, Junta de Andalucía': 'Government',
            'Fundacja na rzecz Nauki Polskiej': 'Foundation',
            'Saskatchewan Pulse Growers': 'Industry Nonprofit',
            'CSIR - Indian Institute of Chemical Biology': 'Government',
            'Indian Institute of Science Education and Research Pune': 'University',
        }
        for name, category in cases.items():
            self.assertEqual(classify_by_name(name), category, name)


class ExploreIndexTests(TestCase):
    """utils/explore.py: institutions from affiliations, ranked suggestions, one view of studies."""

    def test_institution_names(self):
        from networkviewer.utils.explore import institutions_in_entry

        self.assertEqual(
            institutions_in_entry('Department of Chemistry, Stanford University, Stanford, California 94305, United States'),
            ('Stanford University',),
        )
        self.assertEqual(
            institutions_in_entry('College of Environmental Science and Engineering, Peking University, Beijing 100871, China'),
            ('Peking University',),
        )
        self.assertEqual(
            institutions_in_entry('Research Center for Eco-Environmental Sciences, Chinese Academy of Sciences, Beijing 100085, China'),
            ('Chinese Academy of Sciences',),
        )
        self.assertEqual(institutions_in_entry('Department of Chemistry, 12 Main Street'), ())

    def test_rank_names_puts_word_starts_and_big_names_first(self):
        from networkviewer.utils.explore import rank_names

        names = ['Ouyang Foundation', 'Yang Trust', 'Yangtze Fund', 'Big Yang Co']
        counts = {'Yangtze Fund': 50, 'Yang Trust': 3, 'Big Yang Co': 9}
        self.assertEqual(rank_names('yang', names, counts), ['Yangtze Fund', 'Yang Trust', 'Big Yang Co', 'Ouyang Foundation'])
        self.assertEqual(rank_names('y', [], {}), [])

    def _index(self):
        from types import SimpleNamespace
        from networkviewer.utils.explore import StudyIndex

        main = pd.DataFrame({
            'Funding Sources': ['Acme Corp; NSF', 'NSF', 'NSF', ''],
            'Authors': ['One, A., Two, B.', 'Two, B., Three, C.', 'Three, C., Four, D.', 'One, A.'],
            'Chemicals with InChIKey': ['benzene (UHOVQNZJYSORNB-UHFFFAOYSA-N)', 'benzene (UHOVQNZJYSORNB-UHFFFAOYSA-N); toluene (YXFVVABEGXRONW-UHFFFAOYSA-N)', 'epa', ''],
            'Affiliations': ['Acme Corp, Houston, Texas 77002, United States | Stanford University, Stanford, CA 94305, United States',
                             'Stanford University, Stanford, CA 94305, United States | Yale University, New Haven, CT 06520, United States',
                             'Yale University, New Haven, CT 06520, United States', ''],
        })
        ties = SimpleNamespace(years=[2010, 2015, 2020, None], groups=['both', 'neither', 'authored', 'neither'])
        categories = {'Acme Corp': 'Company', 'NSF': 'Government'}
        return StudyIndex(main, ties, lambda name: categories.get(name, 'Unknown'), {}, lambda entries: ['United States' for _ in entries])

    def test_view_counts_studies_and_industry_ties(self):
        index = self._index()
        items, total = index.view([0, 1, 2, 3], 'institutions')
        by_name = {item['name']: item for item in items}
        self.assertEqual(by_name['Stanford University']['studies'], 2)
        self.assertEqual(by_name['Stanford University']['industry_any'], 1)
        self.assertEqual(by_name['Stanford University']['industry_funded'], 1)
        self.assertEqual(by_name['Yale University']['industry_authored'], 1)
        chemicals, _ = index.view([0, 1, 2], 'chemicals')
        self.assertEqual([(c['name'], c['studies']) for c in chemicals], [('Benzene', 2), ('Toluene', 1)])  # "epa" is not a chemical
        funders, _ = index.view([0, 1, 2], 'funders', funder_type='company')
        self.assertEqual([(f['name'], f['category']) for f in funders], [('Acme Corp', 'Company')])
        coauthors, _ = index.view([1, 2], 'coauthors', exclude=('Three, C.',))
        self.assertEqual(sorted(c['name'] for c in coauthors), ['Four, D.', 'Two, B.'])

    def test_filters(self):
        index = self._index()
        self.assertEqual(index.filter_positions([0, 1, 2, 3], industry='only'), [0, 2])
        self.assertEqual(index.filter_positions([0, 1, 2, 3], year_from=2012, year_to=2018), [1])
        self.assertEqual(index.tie_summary([0, 1, 2]), {'both': 1, 'funded': 0, 'authored': 1, 'neither': 1})
        self.assertEqual(index.year_range([0, 1, 2, 3]), [2010, 2020])


class ExploreAPITests(TestCase):
    def test_bad_kind_and_view_are_rejected(self):
        from rest_framework.test import APIRequestFactory
        from networkviewer import api_views

        factory = APIRequestFactory()
        response = api_views.ExploreAPI.as_view()(factory.get('/api/explore/', {'kind': 'x', 'name': 'y'}))
        self.assertEqual(response.status_code, 400)
        response = api_views.ExploreAPI.as_view()(factory.get('/api/explore/', {'kind': 'funder', 'name': 'y', 'view': 'funders'}))
        self.assertEqual(response.status_code, 400)
        response = api_views.SuggestAPI.as_view()(factory.get('/api/suggest/', {'kind': 'funder', 'q': 'a'}))
        self.assertEqual(response.data['suggestions'], [])


class ResearcherPersonTests(TestCase):
    def test_matches_carry_the_person_that_explore_takes(self):
        from rest_framework.test import APIRequestFactory
        from networkviewer import api_views
        from networkviewer.network_functions import comparing_researchers

        if comparing_researchers.empty:
            self.skipTest('no researcher data loaded')
        position = int(comparing_researchers['StudyCount'].astype(int).values.argmax())
        name = comparing_researchers.iloc[position]['Researcher']
        factory = APIRequestFactory()
        response = api_views.ResearcherSearchAPI.as_view()(
            factory.post('/api/researchers/', {'researcher': name, 'person': position}, format='json'))
        self.assertTrue(response.data['success'])
        self.assertEqual(response.data['profile']['person'], position)
        ties = api_views.IndustryTiesAPI.as_view()(
            factory.get('/api/industry-ties/', {'kind': 'researcher', 'name': name, 'person': position}))
        explore = api_views.ExploreAPI.as_view()(
            factory.get('/api/explore/', {'kind': 'researcher', 'name': name, 'person': position, 'view': 'funders'}))
        self.assertEqual(ties.data['studies'], explore.data['studies'])


class SearchSpeedTests(TestCase):
    """Faster paths give the same answers as the slow ones they replace."""

    def test_funder_counts_match_per_funder_masks(self):
        from networkviewer.network_functions import (
            funding_source_match_mask, funding_source_study_counts, normalize_funding_source_text,
        )

        rows = pd.DataFrame({
            'DOI': ['a', 'a', 'b', 'c', None, None, 'd'],
            'Funding Sources': ['NSF; EPA', 'nsf', 'EPA;  Dow  Chemical', None, 'NSF', 'NIH', ''],
        })
        counts = funding_source_study_counts(rows)
        for name in ['NSF', 'EPA', 'Dow Chemical', 'NIH', 'Nobody']:
            expected = len(rows[funding_source_match_mask(rows['Funding Sources'], name)].drop_duplicates(subset=['DOI']))
            self.assertEqual(counts.get(normalize_funding_source_text(name), 0), expected, name)

    def test_most_frequent_distinct(self):
        from networkviewer.network_functions import _most_frequent_distinct

        values = ['b', 'a', 'b', '', 'c', 'b', 'a']
        self.assertEqual(_most_frequent_distinct(values, limit=5), ['b', 'a', 'c'])
        self.assertEqual(_most_frequent_distinct(values, limit=2), ['b', 'a'])
        self.assertEqual(_most_frequent_distinct(['Smith, J', 'smith, j', 'Doe'], key=str.lower), ['Smith, J', 'Doe'])

    def test_study_index_state_round_trip(self):
        from networkviewer.network_functions import get_study_index
        from networkviewer.utils.explore import StudyIndex

        index = get_study_index()
        copy = StudyIndex.from_state(index.state(), index.ties, index.categorize)
        positions = list(range(min(len(index.funders), 50)))
        for view in ('funders', 'chemicals', 'institutions', 'countries'):
            self.assertEqual(copy.view(positions, view), index.view(positions, view))

    def test_examples_without_name_lists(self):
        from rest_framework.test import APIRequestFactory
        from networkviewer import api_views

        factory = APIRequestFactory()
        for view, key in [(api_views.ChemicalSearchAPI, 'all_chemical_names'),
                          (api_views.CompanySearchAPI, 'all_company_names'),
                          (api_views.ResearcherSearchAPI, 'all_researcher_names')]:
            short = view.as_view()(factory.get('/x/', {'names': '0'}))
            self.assertNotIn(key, short.data)
            full = view.as_view()(factory.get('/x/'))
            self.assertIn(key, full.data)


class ChemicalSynonymTests(TestCase):
    """Names that mean the same chemical or group are merged (chemical_synonyms.py)."""

    KEY_PFOA = 'SNGREZUHAYWORS-UHFFFAOYSA-N'
    KEY_PFOA_ANION = 'SNGREZUHAYWORS-UHFFFAOYSA-M'
    KEY_NO = 'MWUXSHHQAYIFBG-UHFFFAOYSA-N'
    KEY_NOBELIUM = 'ORQBXQOJMQIAOY-UHFFFAOYSA-N'
    KEY_PHENOL = 'ISWSIDIOOBJBQZ-UHFFFAOYSA-N'
    KEY_NITRATE = 'NHNBFGGVMKEFGY-UHFFFAOYSA-N'
    KEY_NITRIC = 'GRYLNZFGIOXLOG-UHFFFAOYSA-N'
    KEY_DBP = 'DOIRQSBPFJWKBE-UHFFFAOYSA-N'
    KEY_BPS = 'VPWNQTHUCYMVMZ-UHFFFAOYSA-N'

    def setUp(self):
        from networkviewer.utils import chemical_synonyms
        self.cs = chemical_synonyms
        counts = {
            ('pcb', None): 60, ('pcbs', None): 90, ('polychlorinated biphenyls', None): 70,
            ('polychlorinated biphenyl', None): 15,
            ('pfas', None): 30, ('perfluoroalkyl', None): 25, ('perfluoroalkyl acids', None): 15,
            ('polyfluoroalkyl', None): 60, ('pfaas', None): 12,
            ('pfcas', None): 20, ('perfluorocarboxylic acids', None): 6,
            ('pfoa', self.KEY_PFOA): 50, ('perfluorooctanoic acid', self.KEY_PFOA): 40,
            ('perfluorooctanoate', self.KEY_PFOA_ANION): 14,
            ('no', self.KEY_NOBELIUM): 80, ('nitric oxide', self.KEY_NO): 40,
            ('mehg', None): 30, ('methylmercury', 'JJWSNOOGIUMOEE-UHFFFAOYSA-N'): 35,
            ('phenol', self.KEY_PHENOL): 50, ('phenols', None): 35,
            ('carbon', 'OKTJSMMVPCPJKN-UHFFFAOYSA-N'): 800, ('carbons', None): 30,
            ('nitrate', self.KEY_NITRATE): 100, ('nitric acid', self.KEY_NITRIC): 20,
            ('dbp', self.KEY_DBP): 14, ('dbps', None): 5,
            ('bisphenol s', self.KEY_BPS): 8, ('bisphenols', None): 6,
            ('graphene oxide', None): 15, ('graphene-oxide', None): 2,
            ('sulphate', None): 3, ('sulfate', 'QAOWNCQODCNURD-UHFFFAOYSA-L'): 100,
            ('pla', 'SIOXPEMLGUPBBT-UHFFFAOYSA-N'): 14, ('polylactic acid', None): 7,
        }
        self.name_map, self.key_map = self.cs.build_synonyms(counts)

    def canonical(self, name):
        return self.name_map.get(name, (name, None))[0]

    def test_group_names_merge(self):
        for name in ['pcb', 'pcbs', 'polychlorinated biphenyls', 'polychlorinated biphenyl']:
            self.assertEqual(self.canonical(name), 'pcbs')
        for name in ['pfas', 'perfluoroalkyl', 'perfluoroalkyl acids', 'polyfluoroalkyl', 'pfaas']:
            self.assertEqual(self.canonical(name), 'pfas')
        self.assertIsNone(self.name_map['pcb'][1])
        # PFCAs are a subgroup of their own, not merged into PFAS.
        self.assertEqual(self.canonical('perfluorocarboxylic acids'), 'pfcas')

    def test_acronym_takes_the_full_names_key(self):
        self.assertEqual(self.name_map['no'], ('no', self.KEY_NO))
        self.assertEqual(self.name_map['nitric oxide'][1], self.KEY_NO)
        self.assertEqual(self.canonical('mehg'), 'methylmercury')
        # The full name has no key, so the acronym's guessed key is dropped.
        self.assertEqual(self.name_map['pla'], ('pla', None))

    def test_acid_and_anion_share_a_key(self):
        self.assertEqual(self.key_map.get(self.KEY_PFOA_ANION), self.KEY_PFOA)
        self.assertNotIn(self.KEY_NITRIC, self.key_map)
        self.assertNotIn(self.KEY_NITRATE, self.key_map)

    def test_plurals_and_spellings(self):
        self.assertEqual(self.canonical('carbons'), 'carbon')
        self.assertEqual(self.canonical('graphene-oxide'), 'graphene oxide')
        self.assertEqual(self.canonical('sulphate'), 'sulfate')
        # One compound vs a class: kept apart.
        self.assertNotIn('phenols', self.name_map)
        self.assertNotIn('dbps', self.name_map)
        self.assertNotEqual(self.canonical('bisphenol s'), self.canonical('bisphenols'))

    def test_acronym_shown_after_full_name(self):
        display = self.cs.build_synonyms.last_display
        # PFOA, its full name and its anion are one entry, shown with both.
        for name in ['pfoa', 'perfluorooctanoic acid', 'perfluorooctanoate']:
            self.assertEqual(display[name], ('perfluorooctanoic acid', 'pfoa'))
        self.assertEqual(display['methylmercury'], ('methylmercury', 'mehg'))
        # Classes use their own full name and acronym.
        self.assertEqual(display['pcb'], ('polychlorinated biphenyls', 'pcbs'))
        self.assertEqual(display['pfaas'], ('per- and polyfluoroalkyl substances', 'pfas'))
        # Ambiguous acronyms are never shown with a full name.
        self.assertNotIn('dbp', display)
        # The shown form finds the chemical too.
        self.assertEqual(self.canonical('perfluorooctanoic acid (pfoa)'), 'pfoa')

    def test_display_name_uses_full_name_and_acronym(self):
        from networkviewer.utils import chemical_matching as cm
        old = dict(self.cs._ACRONYM_DISPLAY)
        try:
            self.cs._ACRONYM_DISPLAY.clear()
            self.cs._ACRONYM_DISPLAY.update(self.cs.build_synonyms.last_display)
            cm.chemical_display_name.cache_clear()
            self.assertEqual(cm.chemical_display_name('pfoa'), 'Perfluorooctanoic acid (PFOA)')
            self.assertEqual(cm.chemical_display_name('PCBs'), 'Polychlorinated biphenyls (PCBs)')
            self.assertEqual(cm.chemical_display_name('carbon'), 'Carbon (C)')
            self.assertEqual(cm.chemical_display_name('phenol'), 'Phenol')
        finally:
            self.cs._ACRONYM_DISPLAY.clear(); self.cs._ACRONYM_DISPLAY.update(old)
            cm.chemical_display_name.cache_clear()

    def test_parse_uses_merged_names(self):
        from networkviewer.utils import chemical_matching as cm
        old = dict(self.cs._NAME_MAP), dict(self.cs._KEY_MAP)
        try:
            self.cs._NAME_MAP.clear(); self.cs._NAME_MAP.update(self.name_map)
            self.cs._KEY_MAP.clear(); self.cs._KEY_MAP.update(self.key_map)
            entries = cm.parse_chemical_cell(
                'PCB (Error); PCBs (Error); perfluorooctanoate (SNGREZUHAYWORS-UHFFFAOYSA-M)'
            )
            # The anion has PFOA's key up to the protonation letter and
            # starts alike, so it joins the PFOA entry.
            self.assertEqual(entries, [('pcbs', None), ('pfoa', self.KEY_PFOA)])
            self.assertEqual(cm.chemical_lookup_token('PCB'), 'name:pcbs')
            self.assertEqual(cm.chemical_lookup_token(self.KEY_PFOA_ANION), 'key:' + self.KEY_PFOA)
        finally:
            self.cs._NAME_MAP.clear(); self.cs._NAME_MAP.update(old[0])
            self.cs._KEY_MAP.clear(); self.cs._KEY_MAP.update(old[1])


class NonChemicalNameTests(TestCase):
    """Organisms, authors, isotope ratios, bonds and units are not chemicals (scripts/find_non_chemicals.py)."""

    def test_found_non_chemicals_are_dropped(self):
        from networkviewer.utils.chemical_groups import is_non_chemical
        for name in ['Bifidobacterium', 'Pseudonocardia dioxanivorans CB1190', 'Schwartz JD',
                     'Δδ13C', 'delta(15)N', 'C-Cl', 'cis-DCE · m(-2)', 'Goldstein DA']:
            self.assertTrue(is_non_chemical(name), name)
        # Real chemicals that look alike stay.
        for name in ['Benzene', 'δ-MnO2', 'Δ9-THC', 'Fe-Mn', 'Black phosphorus', 'Steviol glycosides']:
            self.assertFalse(is_non_chemical(name), name)

    def test_rules(self):
        import importlib.util
        from pathlib import Path
        spec = importlib.util.spec_from_file_location(
            'find_non_chemicals', Path(__file__).resolve().parents[1] / 'scripts' / 'find_non_chemicals.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        keyed = {'benzene', 'steviol glycosides'}
        words = {'steviol', 'glycosides', 'benzene', 'black', 'phosphorus'}
        common = {'pcb'}
        reason = lambda name: module.reason(name, keyed, words, common)
        self.assertEqual(reason('Bifidobacterium'), 'organism')
        self.assertEqual(reason('Pseudomonas syringae'), 'organism')
        self.assertEqual(reason('Schwartz JD'), 'author name')
        self.assertEqual(reason('δ13C'), 'isotope ratio')
        self.assertEqual(reason('C-Cl'), 'chemical bond')
        self.assertEqual(reason('cis-DCE · m(-2)'), 'number with units')
        for name in ['Benzene', 'Sheboygan PCB', 'Black phosphorus', 'Pt-Rh', 'δ-MnO2', 'Δ9-THC', 'Liquefied petroleum gas']:
            self.assertIsNone(reason(name), name)


class SnapshotKeyTests(TestCase):
    """export_snapshot's file names must match src/services/snapshot.ts in the frontend."""

    def test_keys_match_the_frontend(self):
        from networkviewer.management.commands.export_snapshot import snapshot_key
        # Values computed by snapshotKey() in the frontend.
        self.assertEqual(snapshot_key('funding-stats/'), 'funding-stats-a2dd7581')
        self.assertEqual(
            snapshot_key('funding-hierarchy/?category=industry nonprofit&top_n=20'),
            'funding-hierarchy-category-industry-nonprofit-top-n-20-df880517',
        )
