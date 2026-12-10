"""
URL configuration for ProjectPrixio project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path, re_path
from django.contrib.staticfiles.views import serve as staticfiles_serve
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
"""
ProjectPrixio URL Configuration
"""
"""
ProjectPrixio URL Configuration
"""
from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.contrib.staticfiles.views import serve as staticfiles_serve
from django.views.i18n import set_language

from PrixioApp.views import register  # ajout

urlpatterns = [
    path("admin/", admin.site.urls),
    path("rosetta/", include("rosetta.urls")),
    path("i18n/setlang/", set_language, name="set_language"),

    # Auth Django standard : login, logout, password reset/change
    path("accounts/", include("django.contrib.auth.urls")),
    path("", include(("PricingApp.urls", "PricingApp"), namespace="PricingApp")),  # ← ajout
    # Inscription (vue custom, un seul template)
    path("accounts/register/", register, name="register"),
]

urlpatterns += i18n_patterns(
    path("", include(("CoreApp.urls", "CoreApp"), namespace="CoreApp")),
    path("", include(("PrixioApp.urls", "PrixioApp"), namespace="PrixioApp")),
    path("", include(("CatalogApp.urls", "CatalogApp"), namespace="CatalogApp")),
    path("bot/", include(("SalesBotApp.urls", "SalesBotApp"), namespace="SalesBotApp")),
    path("omni/", include(("OmniScopeApp.urls", "OmniScopeApp"), namespace="OmniScopeApp")),
    prefix_default_language=False,
)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    # Serving /static/ EXPLICITE (indispensable avec gunicorn)
    urlpatterns += [
        re_path(r'^static/(?P<path>.*)$', staticfiles_serve, {'insecure': True}),
    ]