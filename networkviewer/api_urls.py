from django.urls import path
from .api_views import (
    ChemicalSearchAPI,
    CompanySearchAPI,
    UniversitySearchAPI,
    ResearcherSearchAPI,
    FundingTableAPI,
    FundingSourceStatsAPI,
    FundingSourceHierarchyAPI,
    FundingSourceStudiesAPI,
    DataInfoAPI,
    FunderFamiliesAPI,
    FundingInsightsAPI,
    IndustryTiesAPI,
    ExploreAPI,
    SuggestAPI,
)

urlpatterns = [
    path('chemicals/', ChemicalSearchAPI.as_view(), name='chemical-search-api'),
    path('companies/', CompanySearchAPI.as_view(), name='company-search-api'),
    path('universities/', UniversitySearchAPI.as_view(), name='university-search-api'),
    path('researchers/', ResearcherSearchAPI.as_view(), name='researcher-search-api'),
    path('funding-table/', FundingTableAPI.as_view(), name='funding-table-api'),
    path('funding-stats/', FundingSourceStatsAPI.as_view(), name='funding-stats-api'),
    path('funding-hierarchy/', FundingSourceHierarchyAPI.as_view(), name='funding-hierarchy-api'),
    path('funding-insights/', FundingInsightsAPI.as_view(), name='funding-insights-api'),
    path('explore/', ExploreAPI.as_view(), name='explore-api'),
    path('suggest/', SuggestAPI.as_view(), name='suggest-api'),
    path('industry-ties/', IndustryTiesAPI.as_view(), name='industry-ties-api'),
    path('funder-families/', FunderFamiliesAPI.as_view(), name='funder-families-api'),
    path('data-info/', DataInfoAPI.as_view(), name='data-info-api'),
    path('funding-source-studies/', FundingSourceStudiesAPI.as_view(), name='funding-source-studies-api'),
]