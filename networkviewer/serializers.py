from rest_framework import serializers

from .utils.chemical_groups import GROUP_OPTIONS as CHEMICAL_GROUP_OPTIONS

class ChemicalSearchSerializer(serializers.Serializer):
    chemical = serializers.CharField(max_length=200, required=False, allow_blank=True)
    inchikey = serializers.CharField(max_length=200, required=False, allow_blank=True)

class CompanySearchSerializer(serializers.Serializer):
    company = serializers.CharField(max_length=200)
    category = serializers.ChoiceField(
        choices=['Affiliations', 'Chemicals', 'Researchers', 'Universities'],
        default='Affiliations'
    )
    chemical_group = serializers.ChoiceField(
        choices=CHEMICAL_GROUP_OPTIONS,
        default='All'
    )
    sep_country = serializers.BooleanField(default=False)

class UniversitySearchSerializer(serializers.Serializer):
    university = serializers.CharField(max_length=200)
    category = serializers.ChoiceField(
        choices=['Chemicals', 'Funding Sources'],
        default='Funding Sources'
    )
    chemical_group = serializers.ChoiceField(
        choices=CHEMICAL_GROUP_OPTIONS,
        default='All'
    )

class ResearcherSearchSerializer(serializers.Serializer):
    researcher = serializers.CharField(max_length=200)
    selected_index = serializers.IntegerField(required=False, allow_null=True)
    # Row of comparing_researchers picked in the search box suggestions (/api/suggest/).
    person = serializers.IntegerField(required=False, allow_null=True)
    combine = serializers.BooleanField(default=False)
    category = serializers.ChoiceField(
        choices=['Funding Sources', 'Collaborators'],
        default='Funding Sources'
    )