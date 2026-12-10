"""URLs OmniScope — API DRF conditionnelle pour résilience."""
from django.urls import path

from . import views

try:
    from . import api
    _API_OK = bool(getattr(api, "DRF_AVAILABLE", False))
except Exception:
    api = None
    _API_OK = False

app_name = "OmniScopeApp"

urlpatterns = [
    path("", views.search_home, name="search_home"),
    path("search/", views.submit_search, name="submit_search"),
    path("healthz/", views.healthz, name="healthz"),
    path("metrics/", views.metrics_view, name="metrics"),
    path("preset/<int:pk>/", views.preset_detail, name="preset_detail"),
    path("query/<uuid:pk>/", views.query_detail, name="query_detail"),
    path("query/<uuid:pk>/status/", views.query_status, name="query_status"),
    path("query/<uuid:pk>/findings/", views.query_findings, name="query_findings"),
    path("query/<uuid:pk>/coverage/", views.query_coverage, name="query_coverage"),
    path("query/<uuid:pk>/export/", views.query_export, name="query_export"),
]

if _API_OK:
    urlpatterns += [
        path("api/queries/",
             api.QueryViewSet.as_view({"get": "list", "post": "create"}),
             name="api_queries"),
        path("api/queries/<uuid:pk>/",
             api.QueryViewSet.as_view({"get": "retrieve"}),
             name="api_query_detail"),
        path("api/findings/",
             api.FindingViewSet.as_view({"get": "list"}),
             name="api_findings"),
    ]
