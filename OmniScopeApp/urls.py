"""URLs OmniScope — page unifiée + API JSON + exports + alertes.

Organisation :
  1. Page unifiée   /omni/                       → idle (presets + récents)
                    /omni/?query=<pk>            → résultats actifs
  2. Soumission     /omni/search/                → POST crée SearchQuery + redirect
  3. API JSON       /omni/query/<pk>/status/     → polling JS
                    /omni/query/<pk>/findings/   → side panel + compare
                    /omni/query/<pk>/coverage/   → couverture & limites
  4. Exports        /omni/query/<pk>/export/?format=json|csv|md|pdf
  5. Alertes        /omni/query/<pk>/alert/      → POST create
                    /omni/alert/<pk>/toggle/     → POST
                    /omni/alert/<pk>/delete/     → POST
                    /omni/alert/<pk>/test/       → POST (debug)
  6. Compat         /omni/query/<pk>/            → redirect → /omni/?query=<pk>
                    /omni/alerts/                → redirect → /omni/?drawer=alerts
                    /omni/alert/<pk>/            → redirect → /omni/?drawer=alerts&alert=<pk>
  7. Ops            /omni/healthz/               → liveness DB
                    /omni/metrics/               → Prometheus
  8. Presets        /omni/preset/<pk>/           → JSON pour auto-fill form
  9. API DRF        /omni/api/...                → conditionnel à DRF
"""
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
    # ─── 1. Page unifiée ─────────────────────────────────────────
    path("", views.search_home, name="search_home"),
    path("search/", views.submit_search, name="submit_search"),

    # ─── 2. API JSON (polling + side panel) ──────────────────────
    path("query/<uuid:pk>/status/", views.query_status, name="query_status"),
    path("query/<uuid:pk>/findings/", views.query_findings, name="query_findings"),
    path("query/<uuid:pk>/coverage/", views.query_coverage, name="query_coverage"),

    # ─── 3. Exports ──────────────────────────────────────────────
    path("query/<uuid:pk>/export/", views.query_export, name="query_export"),

    # ─── 4. Alertes ──────────────────────────────────────────────
    path("query/<uuid:pk>/alert/", views.alert_create, name="alert_create"),
    path("alert/<uuid:pk>/toggle/", views.alert_toggle, name="alert_toggle"),
    path("alert/<uuid:pk>/delete/", views.alert_delete, name="alert_delete"),
    path("alert/<uuid:pk>/test/", views.alert_test, name="alert_test"),

    # ─── 5. Compat (anciennes URLs → redirect vers page unifiée) ─
    path("query/<uuid:pk>/", views.query_detail, name="query_detail"),
    path("alerts/", views.alerts_home, name="alerts_home"),
    path("alert/<uuid:pk>/", views.alert_detail, name="alert_detail"),

    # ─── 6. Presets + ops ────────────────────────────────────────
    path("preset/<int:pk>/", views.preset_detail, name="preset_detail"),
    path("healthz/", views.healthz, name="healthz"),
    path("metrics/", views.metrics_view, name="metrics"),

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