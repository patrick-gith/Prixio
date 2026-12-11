"""Vérification des alertes et notification."""
import hashlib
import json
import logging
from datetime import timedelta

from celery import shared_task
from django.core.mail import send_mail
from django.utils import timezone

from .models import (
    Alert, AlertNotification, Finding, SearchQuery,
)
from .tasks import run_search

logger = logging.getLogger(__name__)


FREQ_TO_DELTA = {
    "hourly": timedelta(hours=1),
    "daily": timedelta(days=1),
    "weekly": timedelta(days=7),
}


def _findings_signature(findings):
    """Hash stable des findings pour détecter les nouveautés."""
    parts = sorted(f"{f.pk}:{f.relevance_score:.0f}" for f in findings)
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def _should_trigger(alert, findings, conflicts):
    """Détermine si une alerte doit se déclencher."""
    if not findings and not conflicts:
        return False, 0
    if alert.only_conflicts and not conflicts:
        return False, 0
    matching = [
        f for f in findings
        if f.relevance_score >= alert.min_relevance
        and f.reliability_score >= alert.min_reliability
    ]
    new_count = len(matching) + (len(conflicts) if alert.only_conflicts else 0)
    return new_count > 0, new_count


@shared_task(queue="collect")
def check_alerts():
    """Tâche Celery Beat : parcourt les alertes actives et les rejoue."""
    now = timezone.now()
    triggered_count = 0
    for alert in Alert.objects.filter(is_active=True).exclude(frequency="manual"):
        delta = FREQ_TO_DELTA.get(alert.frequency)
        if not delta:
            continue
        if alert.last_checked_at and (now - alert.last_checked_at) < delta:
            continue
        try:
            run_alert.apply_async(args=[str(alert.pk)], countdown=2)
            triggered_count += 1
        except Exception as e:
            logger.exception("Erreur scheduling alert %s: %s", alert.pk, e)
    logger.info("check_alerts: %d alerte(s) déclenchée(s)", triggered_count)
    return {"checked": triggered_count}


@shared_task(bind=True, max_retries=1, queue="collect")
def run_alert(self, alert_id):
    """Exécute une alerte : relance la recherche + compare aux anciens findings."""
    try:
        alert = Alert.objects.select_related("user", "source_query").get(pk=alert_id)
    except Alert.DoesNotExist:
        return

    if not alert.source_query:
        logger.warning("Alert %s sans source_query", alert_id)
        return

    # Crée une nouvelle SearchQuery basée sur les critères figés
    new_query = SearchQuery.objects.create(
        user=alert.user,
        raw_input=alert.source_query.raw_input,
        criteria=alert.criteria or alert.source_query.criteria,
        parsed_intent=alert.source_query.parsed_intent,
    )

    try:
        run_search.apply(args=[str(new_query.pk)])
    except Exception as e:
        logger.exception("run_search failed for alert %s: %s", alert_id, e)
        _record_notification(alert, 0, 0, {}, success=False, error=str(e))
        return

    # Attendre que les findings soient prêts (max 3 min)
    import time
    for _ in range(18):
        new_query.refresh_from_db()
        if new_query.status in ("done", "partial", "failed"):
            break
        time.sleep(10)

    findings = list(new_query.findings.all())
    conflicts = list(new_query.facts.filter(is_conflict=True))

    # Comparer avec la signature précédente
    signature = _findings_signature(findings)
    if signature == alert.last_findings_hash:
        alert.last_checked_at = timezone.now()
        alert.save(update_fields=["last_checked_at"])
        logger.info("Alert %s : aucun nouveau finding", alert_id)
        return

    should, count = _should_trigger(alert, findings, conflicts)
    if not should:
        alert.last_checked_at = timezone.now()
        alert.save(update_fields=["last_checked_at"])
        return

    # Envoyer notification
    payload = {
        "alert_name": alert.name,
        "query_id": str(new_query.pk),
        "findings_count": len(findings),
        "conflicts_count": len(conflicts),
        "top_findings": [
            {"title": f.title, "relevance": f.relevance_score,
             "reliability": f.reliability_score}
            for f in sorted(findings, key=lambda x: -x.relevance_score)[:5]
        ],
    }
    try:
        _send_notification(alert, payload)
        _record_notification(alert, count, len(conflicts), payload, success=True)
    except Exception as e:
        logger.exception("notify failed for alert %s: %s", alert_id, e)
        _record_notification(alert, count, len(conflicts), payload, success=False, error=str(e))

    alert.last_checked_at = timezone.now()
    alert.last_findings_hash = signature
    alert.save(update_fields=["last_checked_at", "last_findings_hash"])


def _send_notification(alert, payload):
    """Envoie selon le channel configuré."""
    if alert.channel == "email":
        to = (alert.channel_config or {}).get("email") or alert.user.email
        if not to:
            raise ValueError("Pas d'email configuré")
        subject = f"[OmniScope] Alerte : {alert.name}"
        body = _build_email_body(alert, payload)
        send_mail(subject, body, None, [to], fail_silently=False)

    elif alert.channel == "telegram":
        import httpx
        from django.conf import settings
        token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
        chat_id = (alert.channel_config or {}).get("telegram")
        if not token or not chat_id:
            raise ValueError("Telegram non configuré")
        text = _build_telegram_body(alert, payload)
        httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
            timeout=15,
        )

    elif alert.channel == "webhook":
        import httpx
        url = (alert.channel_config or {}).get("url")
        if not url:
            raise ValueError("Webhook URL manquante")
        httpx.post(url, json=payload, timeout=20)

    elif alert.channel == "inapp":
        # Juste créer une AlertNotification (visible dans le dashboard)
        pass

    else:
        raise ValueError(f"Channel inconnu: {alert.channel}")


def _record_notification(alert, new_count, conflicts, payload, success, error=""):
    AlertNotification.objects.create(
        alert=alert, new_findings_count=new_count,
        conflicts_count=conflicts, payload=payload,
        channel=alert.channel, success=success, error_message=error[:500],
    )


def _build_email_body(alert, payload):
    lines = [
        f"Bonjour {alert.user.username},",
        "",
        f"Votre alerte « {alert.name} » a détecté de nouveaux résultats :",
        f"  • {payload['findings_count']} finding(s)",
        f"  • {payload['conflicts_count']} conflit(s)",
        "",
        "Top 5 findings :",
    ]
    for i, f in enumerate(payload.get("top_findings", []), 1):
        lines.append(
            f"  {i}. {f['title'][:80]} "
            f"(pert. {f['relevance']:.0f}, fiab. {f['reliability']:.0f})"
        )
    lines.append("")
    lines.append("Voir les résultats sur OmniScope.")
    return "\n".join(lines)


def _build_telegram_body(alert, payload):
    lines = [
        f"🔔 *{alert.name}*",
        f"{payload['findings_count']} finding(s), {payload['conflicts_count']} conflit(s)",
        "",
    ]
    for f in payload.get("top_findings", [])[:3]:
        lines.append(f"• {f['title'][:60]}")
    return "\n".join(lines)
