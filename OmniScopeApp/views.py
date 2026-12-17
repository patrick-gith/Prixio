import csv
import io
import json
from urllib.parse import urlparse

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .forms import SearchQueryForm
from .models import Alert, PresetQuestion, SearchQuery
from .rate_limit import check_rate_limit
from .tasks import run_search


def _encrypt_db_target(raw):
    """Chiffre les credentials DB avant persistance."""
    if not raw:
        return raw
    raw = raw.strip()
    if raw.startswith("db:") and not raw.startswith("db:ENC["):
        creds = raw[3:].strip()
        if creds:
            from .crypto import encrypt
            return f"db:ENC[{encrypt(creds)}]"
    elif raw.startswith(("postgres://", "postgresql://", "mongodb://", "redis://")):
        from .crypto import encrypt
        return f"db:ENC[{encrypt(raw)}]"
    return raw


# ═══════════════════════════════════════════════════════════════════
#  CONTEXTE PARTAGÉ (page unifiée)
# ═══════════════════════════════════════════════════════════════════

def _load_query_context(query):
    """Charge tout le contexte d'une SearchQuery en un seul appel."""
    findings = list(query.findings.prefetch_related("sources"))
    facts = list(query.facts.all())
    conflicts = [f for f in facts if f.is_conflict]

    by_category = {}
    for f in findings:
        cat = f.category or "autre"
        by_category[cat] = by_category.get(cat, 0) + 1

    by_source = {}
    for f in findings:
        for s in f.sources.all()[:3]:
            d = urlparse(s.url or "").netloc or "(local)"
            by_source[d] = by_source.get(d, 0) + 1

    chart_data = {
        "by_category": by_category,
        "by_source": by_source,
        "score_buckets": {
            "high": sum(1 for f in findings if f.relevance_score >= 75),
            "mid":  sum(1 for f in findings if 50 <= f.relevance_score < 75),
            "low":  sum(1 for f in findings if f.relevance_score < 50),
        },
    }

    subtasks = list(query.subtasks.all())
    success_count = sum(1 for st in subtasks if st.status == "success")
    kpis = {
        "findings": len(findings),
        "conflicts": len(conflicts),
        "facts": len(facts),
        "sources": success_count,
        "blocked": sum(1 for st in subtasks if st.status == "blocked"),
        "failed": sum(1 for st in subtasks if st.status == "failed"),
        "coverage": round(100 * success_count / len(subtasks), 1) if subtasks else 0,
    }

    coverage = {
        "blocked": [
            {"target": st.target, "engine": st.engine, "error": st.error_message}
            for st in subtasks if st.status == "blocked"
        ],
        "partial": [
            {"target": st.target, "engine": st.engine}
            for st in subtasks if st.status == "partial"
        ],
        "failed": [
            {"target": st.target, "engine": st.engine, "error": st.error_message}
            for st in subtasks if st.status == "failed"
        ],
    }

    return {
        "findings": findings,
        "facts": facts,
        "conflicts": conflicts,
        "synthesis": (query.strategy or {}).get("synthesis", ""),
        "kpis": kpis,
        "coverage": coverage,
        "chart_data": chart_data,   # dict → json_script côté template
        "subtasks": subtasks,
    }


# ═══════════════════════════════════════════════════════════════════
#  PAGE UNIFIÉE — saisie + résultats + alertes
# ═══════════════════════════════════════════════════════════════════

@login_required
def search_home(request):
    """Vue unifiée : idle (presets + récents) ou actif (?query=<pk>)."""
    query = None
    qctx = None

    query_id = request.GET.get("query")
    if query_id:
        try:
            query = SearchQuery.objects.get(pk=query_id, user=request.user)
            qctx = _load_query_context(query)
        except Exception:
            # UUID invalide, requête inexistante ou appartenant à un autre user
            query = None
            qctx = None

    recent = SearchQuery.objects.filter(user=request.user)[:20]
    alerts = (
        Alert.objects.filter(user=request.user)
        .prefetch_related("notifications")
        .order_by("-created_at")[:30]
    )
    presets = (
        PresetQuestion.objects.filter(is_active=True)
        .order_by("category", "order", "label")
    )

    return render(request, "OmniScopeApp/omni_home.html", {
        "form": SearchQueryForm(),
        "query": query,
        "qctx": qctx,
        "recent_queries": recent,
        "alerts": alerts,
        "presets": presets,
    })


@login_required
@require_http_methods(["POST"])
def submit_search(request):
    """Crée la SearchQuery et redirige vers la page unifiée."""
    rl = getattr(settings, "OMNI_RATE_LIMIT", {}).get("submit_search", (10, 60))
    ok, msg = check_rate_limit(request, "submit_search", *rl)
    if not ok:
        return JsonResponse({"error": "rate_limited", "message": msg}, status=429)

    form = SearchQueryForm(request.POST)
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if not form.is_valid():
        if is_ajax:
            return JsonResponse({"errors": form.errors}, status=400)
        messages.error(request, "Formulaire invalide.")
        current_q = request.POST.get("current_query") or ""
        return redirect(f"/omni/?query={current_q}" if current_q else "/omni/")

    query = form.save(commit=False)
    query.user = request.user
    query.criteria = form.cleaned_criteria()
    query.raw_input = _encrypt_db_target(query.raw_input)
    query.save()
    run_search.delay(str(query.pk))

    if is_ajax:
        return JsonResponse({
            "query_id": str(query.pk),
            "redirect": f"/omni/?query={query.pk}",
        })

    messages.success(request, "Recherche lancée.")
    return redirect(f"/omni/?query={query.pk}")


@login_required
def query_detail(request, pk):
    """Redirige vers la page unifiée (compat anciens liens)."""
    get_object_or_404(SearchQuery, pk=pk, user=request.user)
    return redirect(f"/omni/?query={pk}")


# ═══════════════════════════════════════════════════════════════════
#  UTILITAIRES
# ═══════════════════════════════════════════════════════════════════

@login_required
def preset_detail(request, pk):
    p = get_object_or_404(PresetQuestion, pk=pk, is_active=True)
    return JsonResponse({
        "label": p.label,
        "category": p.category,
        "prompt_template": p.prompt_template,
        "default_criteria": p.default_criteria or {},
    })


def healthz(request):
    from django.db import connection
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
        return JsonResponse({"status": "ok", "db": "ok"})
    except Exception as e:
        return JsonResponse({"status": "degraded", "db": str(e)[:200]}, status=503)


def metrics_view(request):
    try:
        from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
        return HttpResponse(generate_latest(), content_type=CONTENT_TYPE_LATEST)
    except ImportError:
        return HttpResponse("# prometheus_client absent\n", content_type="text/plain")


# ═══════════════════════════════════════════════════════════════════
#  API JSON (polling + side panel)
# ═══════════════════════════════════════════════════════════════════

@login_required
def query_status(request, pk):
    query = get_object_or_404(SearchQuery, pk=pk, user=request.user)
    subtasks = list(query.subtasks.values(
        "id", "engine", "status", "cost_ms", "error_message",
    ))
    return JsonResponse({
        "status": query.status,
        "status_display": query.get_status_display(),
        "strategy": query.strategy,
        "subtasks": subtasks,
        "findings_count": query.findings.count(),
        "conflicts_count": query.facts.filter(is_conflict=True).count(),
    })


@login_required
def query_findings(request, pk):
    query = get_object_or_404(SearchQuery, pk=pk, user=request.user)
    payload = []
    for f in query.findings.prefetch_related("sources"):
        payload.append({
            "id": str(f.pk), "title": f.title, "summary": f.summary,
            "category": f.category,
            "relevance": f.relevance_score,
            "reliability": f.reliability_score,
            "availability": f.availability_score,
            "confidence": f.confidence,
            "confidence_color": f.confidence_color,
            "is_conflict": f.is_conflict,
            "job_posting": (f.evidence or {}).get("job_posting"),
            "sources": [{"url": s.url, "title": s.title}
                        for s in f.sources.all()[:5]],
        })
    return JsonResponse({"findings": payload})


@login_required
def query_coverage(request, pk):
    query = get_object_or_404(SearchQuery, pk=pk, user=request.user)
    subtasks = list(query.subtasks.values(
        "engine", "status", "target", "error_message",
    ))
    blocked = [s for s in subtasks if s["status"] == "blocked"]
    partial = [s for s in subtasks if s["status"] == "partial"]
    failed = [s for s in subtasks if s["status"] == "failed"]
    return JsonResponse({
        "summary": {
            "total": len(subtasks),
            "success": sum(1 for s in subtasks if s["status"] == "success"),
            "partial": len(partial),
            "blocked": len(blocked),
            "failed": len(failed),
        },
        "blocked_sources": blocked,
        "partial_sources": partial,
        "failed_sources": failed,
        "conflicts": [
            {"entity": f.entity, "attribute": f.attribute,
             "value": f.value, "confidence": f.confidence,
             "group": f.conflict_group}
            for f in query.facts.filter(is_conflict=True)[:50]
        ],
    })


# ═══════════════════════════════════════════════════════════════════
#  EXPORTS (JSON / CSV / MD / PDF)
# ═══════════════════════════════════════════════════════════════════

@login_required
def query_export(request, pk):
    rl = getattr(settings, "OMNI_RATE_LIMIT", {}).get("export", (20, 60))
    ok, msg = check_rate_limit(request, "export", *rl)
    if not ok:
        return JsonResponse({"error": "rate_limited", "message": msg}, status=429)

    query = get_object_or_404(SearchQuery, pk=pk, user=request.user)
    fmt = request.GET.get("format", "json").lower()
    findings = list(query.findings.prefetch_related("sources"))
    facts = list(query.facts.all())
    conflicts = [f for f in facts if f.is_conflict]
    synthesis = (query.strategy or {}).get("synthesis", "")

    if fmt == "json":
        data = {
            "query": {"raw_input": query.raw_input, "status": query.status,
                      "created_at": query.created_at.isoformat()},
            "findings": [
                {"title": f.title, "summary": f.summary, "category": f.category,
                 "relevance": f.relevance_score, "reliability": f.reliability_score,
                 "availability": f.availability_score, "confidence": f.confidence,
                 "is_conflict": f.is_conflict,
                 "sources": [{"url": s.url, "title": s.title}
                             for s in f.sources.all()]}
                for f in findings
            ],
            "facts": [
                {"entity": fa.entity, "attribute": fa.attribute, "value": fa.value,
                 "confidence": fa.confidence, "is_conflict": fa.is_conflict}
                for fa in facts
            ],
        }
        resp = HttpResponse(
            json.dumps(data, indent=2, ensure_ascii=False, default=str),
            content_type="application/json",
        )
        resp["Content-Disposition"] = f'attachment; filename="omni-{pk}.json"'
        return resp

    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Type", "Titre/Entité", "Catégorie", "Attribut", "Valeur",
                    "Confiance", "Pertinence", "Fiabilité", "Dispo",
                    "Conflit", "Sources"])
        for f in findings:
            w.writerow([
                "finding", f.title, f.category, "", f.summary, f.confidence,
                f.relevance_score, f.reliability_score, f.availability_score,
                "oui" if f.is_conflict else "non",
                " | ".join(s.url for s in f.sources.all()[:3]),
            ])
        for fa in facts:
            w.writerow([
                "fact", fa.entity, "", fa.attribute, fa.value,
                fa.confidence, "", "", "",
                "oui" if fa.is_conflict else "non", "",
            ])
        resp = HttpResponse(buf.getvalue(),
                            content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="omni-{pk}.csv"'
        return resp

    if fmt == "md":
        lines = [f"# Rapport OmniScope — {query.raw_input}", ""]
        lines.append(f"*Généré le {query.created_at}*")
        lines.append("")
        if synthesis:
            lines.append("## Synthèse")
            lines.append("")
            lines.append(synthesis)
            lines.append("")
        lines.append("## Résultats")
        lines.append("")
        for f in findings:
            lines.append(f"### {f.title}")
            lines.append(f"- Catégorie : {f.category or 'autre'}")
            lines.append(f"- Pertinence : {f.relevance_score}/100")
            lines.append(f"- Fiabilité : {f.reliability_score}/100")
            lines.append(f"- Disponibilité : {f.availability_score}/100")
            lines.append(f"- Confiance : {f.confidence}")
            if f.is_conflict:
                lines.append("- ⚠️ **Conflit détecté**")
            if f.summary:
                lines.append(f"\n{f.summary}")
            srcs = list(f.sources.all()[:5])
            if srcs:
                lines.append("\n**Sources :**")
                for s in srcs:
                    lines.append(f"- <{s.url}>")
            lines.append("")
        resp = HttpResponse("\n".join(lines),
                            content_type="text/markdown; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="omni-{pk}.md"'
        return resp

    if fmt == "pdf":
        ctx = {
            "query": query,
            "findings": findings,
            "facts": facts,
            "conflicts": conflicts,
            "synthesis": synthesis,
        }
        try:
            from weasyprint import HTML
            html = render(
                request, "OmniScopeApp/query_report_pdf.html", ctx,
            ).content.decode("utf-8")
            pdf = HTML(string=html).write_pdf()
            resp = HttpResponse(pdf, content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="omni-{pk}.pdf"'
            return resp
        except Exception as e:
            import traceback
            import logging
            logging.getLogger(__name__).exception("PDF export failed")
            if settings.DEBUG:
                return HttpResponse(
                    f"PDF error: {type(e).__name__}: {e}\n\n"
                    f"{traceback.format_exc()}",
                    content_type="text/plain; charset=utf-8", status=500,
                )
            return render(
                request, "OmniScopeApp/query_report_pdf.html", ctx,
            )

    return JsonResponse({"error": "format non supporté"}, status=400)


# ═══════════════════════════════════════════════════════════════════
#  ALERTES — CRUD (ouverture dans le drawer de la page unifiée)
# ═══════════════════════════════════════════════════════════════════

def _alerts_redirect(request, fallback="/omni/?drawer=alerts"):
    """Respecte `next` si fourni (avec check de sécurité), sinon drawer."""
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and nxt.startswith("/") and not nxt.startswith("//"):
        return redirect(nxt)
    return redirect(fallback)


@login_required
def alerts_home(request):
    """Redirige vers le drawer des alertes sur la page unifiée."""
    return redirect("/omni/?drawer=alerts")


@login_required
@require_http_methods(["POST"])
def alert_create(request, pk):
    query = get_object_or_404(SearchQuery, pk=pk, user=request.user)
    try:
        alert = Alert.objects.create(
            user=request.user,
            source_query=query,
            name=request.POST.get("name") or f"Veille : {query.raw_input[:60]}",
            criteria=query.criteria,
            min_relevance=float(request.POST.get("min_relevance", 70)),
            min_reliability=float(request.POST.get("min_reliability", 60)),
            only_conflicts=request.POST.get("only_conflicts") == "on",
            frequency=request.POST.get("frequency", "daily"),
            channel=request.POST.get("channel", "inapp"),
            channel_config={
                "email": request.POST.get("email", request.user.email),
                "telegram": request.POST.get("telegram", ""),
                "url": request.POST.get("webhook_url", ""),
            },
        )
        messages.success(request, f"Alerte « {alert.name} » créée.")
    except Exception as e:
        messages.error(request, f"Erreur : {e}")
    return redirect(f"/omni/?query={pk}&drawer=alerts")


@login_required
def alert_detail(request, pk):
    """Redirige vers la page unifiée avec le drawer ouvert (compat)."""
    get_object_or_404(Alert, pk=pk, user=request.user)
    return redirect(f"/omni/?drawer=alerts&alert={pk}")


@login_required
@require_http_methods(["POST"])
def alert_toggle(request, pk):
    alert = get_object_or_404(Alert, pk=pk, user=request.user)
    alert.is_active = not alert.is_active
    alert.save(update_fields=["is_active"])
    messages.success(
        request, "Alerte " + ("activée" if alert.is_active else "désactivée")
    )
    return _alerts_redirect(request)


@login_required
@require_http_methods(["POST"])
def alert_delete(request, pk):
    alert = get_object_or_404(Alert, pk=pk, user=request.user)
    alert.delete()
    messages.success(request, "Alerte supprimée")
    return _alerts_redirect(request)


@login_required
@require_http_methods(["POST"])
def alert_test(request, pk):
    from .alerts_task import run_alert
    alert = get_object_or_404(Alert, pk=pk, user=request.user)
    try:
        run_alert.apply_async(args=[str(alert.pk)])
        messages.success(
            request, "Test lancé — vérifiez vos notifications dans 1-2 min."
        )
    except Exception as e:
        messages.error(request, f"Erreur : {e}")
    return _alerts_redirect(request)