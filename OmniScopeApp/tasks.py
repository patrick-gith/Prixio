import hashlib
import logging
from datetime import datetime, time
from urllib.parse import urlparse

from celery import shared_task
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from .engines import get_engine
from .models import (
    DomainKnowledge, Finding, SearchQuery, SourceRecord, SubTask,
)
from .routing import decide, parse_intent

logger = logging.getLogger(__name__)


def _parse_period(criteria):
    """Retourne (dt_from, dt_to) aware, ou (None, None)."""
    period_from = (criteria or {}).get("period_from")
    period_to = (criteria or {}).get("period_to")
    dt_from = dt_to = None
    if period_from:
        d = parse_date(str(period_from))
        if d:
            dt_from = timezone.make_aware(datetime.combine(d, time.min))
    if period_to:
        d = parse_date(str(period_to))
        if d:
            dt_to = timezone.make_aware(datetime.combine(d, time.max))
    return dt_from, dt_to


def _extract_record_date(rec):
    """Extrait une date exploitable depuis rec.metadata['content_date'] ou collected_at."""
    md = rec.metadata or {}
    raw = md.get("content_date")
    if raw:
        try:
            dt = parse_datetime(str(raw))
            if dt is None:
                d = parse_date(str(raw))
                if d:
                    dt = datetime.combine(d, time.min)
            if dt is not None:
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt)
                return dt
        except Exception:
            pass
    return rec.collected_at


def _in_period(rec, dt_from, dt_to):
    if not dt_from and not dt_to:
        return True
    dt = _extract_record_date(rec)
    if dt is None:
        return True
    if dt_from and dt < dt_from:
        return False
    if dt_to and dt > dt_to:
        return False
    return True


@shared_task(bind=True, max_retries=2, queue="collect")
def run_search(self, query_id):
    try:
        query = SearchQuery.objects.get(pk=query_id)
    except SearchQuery.DoesNotExist:
        logger.error("SearchQuery %s introuvable", query_id)
        return

    query.status = "running"
    query.started_at = timezone.now()
    query.save(update_fields=["status", "started_at"])

    try:
        intent = parse_intent(query.raw_input, query.criteria)
        query.parsed_intent = {
            "kind": intent.kind, "target": intent.target,
            "keywords": intent.keywords, "is_ai_oriented": intent.is_ai_oriented,
        }
        decisions = decide(intent, query.criteria)
        query.strategy = {
            "decisions": [
                {"engine": d.engine, "target": d.target,
                 "reason": d.reason, "params": d.params}
                for d in decisions
            ]
        }
        query.save(update_fields=["parsed_intent", "strategy"])

        created_any = False
        for d in decisions:
            if d.engine == "failed":
                # Le routeur a rejeté la requête (whitelist / source_types / domains)
                query.status = "failed"
                query.error_message = (d.reason or "Routing rejected")[:2000]
                query.finished_at = timezone.now()
                query.save(update_fields=["status", "error_message", "finished_at"])
                logger.info("Routing failed: %s", d.reason)
                continue
            st = SubTask.objects.create(
                query=query, engine=d.engine, target=d.target, params=d.params,
            )
            run_subtask.delay(str(st.pk))
            created_any = True

        if created_any and query.status == "running":
            aggregate_findings.apply_async(args=[str(query.pk)], countdown=3)
    except Exception as e:
        logger.exception("Erreur run_search")
        query.status = "failed"
        query.error_message = str(e)
        query.finished_at = timezone.now()
        query.save(update_fields=["status", "error_message", "finished_at"])


@shared_task(bind=True, max_retries=1, queue="batch")
def run_subtask(self, subtask_id):
    try:
        st = SubTask.objects.get(pk=subtask_id)
    except SubTask.DoesNotExist:
        return
    st.status = "running"
    st.save(update_fields=["status"])

    try:
        engine = get_engine(st.engine)
        budget = (st.query.criteria or {}).get("max_cost_ms")
        result = engine.run_with_budget(st.target, st.params, max_cost_ms=budget)

        st.cost_ms = result.cost_ms
        st.status = result.status if result.status in dict(SubTask.STATUS_CHOICES) else "failed"
        st.finished_at = timezone.now()
        if result.error:
            st.error_message = str(result.error)[:2000]
        st.save()

        if result.content:
            h = hashlib.sha256(
                result.content.encode("utf-8", errors="ignore")
            ).hexdigest()
            content_for_db = result.content[:50_000_000]  # 50 MB cap
            raw_ref = ""
            if len(content_for_db) > 10_000_000:  # 10 MB → S3
                try:
                    from .storage import store_content
                    raw_ref = store_content(h, content_for_db)
                    if raw_ref:
                        content_for_db = ""
                except Exception:
                    pass
            rec = SourceRecord.objects.create(
                subtask=st, url=result.url or st.target,
                title=(result.title or "")[:500],
                content_hash=h,
                raw_content=content_for_db,
                raw_ref=raw_ref,
                format=result.format,
                engine_used=result.engine or st.engine,
                metadata=result.metadata or {},
            )
            try:
                from .enrichment import enrich_record
                enrich_record(rec)
            except Exception as e:
                logger.info("enrich_record skipped: %s", e)

            # LinkedIn : si pas de job_posting + pas d'OG → page probablement
            # minimale (auth-wall, cache edge, anti-bot). Retry une fois avec
            # stealth si c'est un URL LinkedIn.
            if (
                rec.url and "linkedin.com/jobs/view/" in rec.url
                and not (rec.metadata or {}).get("job_posting")
                and not ((rec.metadata or {}).get("open_graph") or {}).get("og:title")
            ):
                logger.info(
                    "LinkedIn page minimale (%d chars, no OG) — retry %s",
                    len(rec.raw_content or ""), rec.url[:60],
                )
                # Crée un 2e subtask stealth pour re-crawler
                retry_st = SubTask.objects.create(
                    query=st.query, engine="stealth", target=rec.url,
                    params={"retry_of": str(st.pk)},
                )
                run_subtask.delay(str(retry_st.pk))
            try:
                extract_entities_and_facts.delay(str(rec.pk))
            except Exception:
                pass
        _update_domain_knowledge(st, result)
    except Exception as e:
        logger.exception("Erreur subtask %s", subtask_id)
        st.status = "failed"
        st.error_message = str(e)[:2000]
        st.finished_at = timezone.now()
        st.save()


def _update_domain_knowledge(subtask, result):
    try:
        domain = urlparse(subtask.target).netloc
    except Exception:
        domain = ""
    if not domain:
        return
    dk, _ = DomainKnowledge.objects.get_or_create(domain=domain)
    rate = dict(dk.engine_success_rate or {})
    entry = dict(rate.get(subtask.engine) or {"ok": 0, "total": 0})
    entry["total"] += 1
    if result.status == "success":
        entry["ok"] += 1
    rate[subtask.engine] = entry
    dk.engine_success_rate = rate
    cost = dict(dk.avg_cost or {})
    prev = cost.get(subtask.engine, result.cost_ms)
    cost[subtask.engine] = int(prev * 0.7 + result.cost_ms * 0.3)
    dk.avg_cost = cost
    if result.status == "blocked":
        dk.protected_score = min(1.0, dk.protected_score + 0.15)
        dk.last_blocked_at = timezone.now()
    elif result.status == "success" and subtask.engine == "stealth":
        dk.protected_score = max(0.0, dk.protected_score - 0.05)
    dk.save()


@shared_task(queue="collect")
def aggregate_findings(query_id):
    try:
        query = SearchQuery.objects.get(pk=query_id)
    except SearchQuery.DoesNotExist:
        return
    if query.status not in ("running", "partial"):
        return
    subtasks = query.subtasks.all()
    pending_or_running = subtasks.filter(status__in=["pending", "running"])
    if pending_or_running.exists():
        # Auto-timeout : un subtask qui n'a pas fini après 6 min est orphelin
        # (typiquement : worker SIGKILL mid-Playwright → status="running" figé).
        from datetime import timedelta
        threshold = timezone.now() - timedelta(minutes=6)
        old_stuck = pending_or_running.filter(created_at__lt=threshold)
        if old_stuck.exists():
            n = old_stuck.count()
            old_stuck.update(
                status="timeout",
                finished_at=timezone.now(),
                error_message="timeout after 6min (worker killed mid-task / engine hung)",
            )
            logger.warning("aggregate_findings: %d subtask(s) timeouté(s)", n)
        # Continuer seulement s'il reste des subtasks récents (vraiment en cours)
        if subtasks.filter(status__in=["pending", "running"]).exists():
            aggregate_findings.apply_async(args=[query_id], countdown=3)
            return

    # ── Filtrage période (period_from / period_to) ──
    dt_from, dt_to = _parse_period(query.criteria)
    period_active = bool(dt_from or dt_to)
    if period_active:
        logger.info("Filtrage période actif : %s → %s", dt_from, dt_to)

    # Dédup hash + fuzzy dedup
    seen, kept = set(), []
    for st in subtasks.filter(status__in=["success", "partial"]):  # partial = données partielles utilisables
        for rec in st.records.all():
            if rec.content_hash in seen:
                continue
            # ── Période : filtre sur content_date ou collected_at ──
            if not _in_period(rec, dt_from, dt_to):
                continue
            seen.add(rec.content_hash)
            kept.append(rec)

    # ── Dédup sémantique (embeddings) ──
    try:
        from .embeddings import is_semantic_duplicate
        semantic_unique = []
        for rec in kept:
            is_dup, _old = is_semantic_duplicate(rec)
            if not is_dup:
                semantic_unique.append(rec)
        kept = semantic_unique
    except Exception as e:
        logger.info("semantic dedup skipped: %s", e)

    try:
        from rapidfuzz import fuzz
        unique = []
        for rec in kept:
            t = (rec.title or "").strip().lower()
            if not t:
                unique.append(rec)
                continue
            dup = False
            for u in unique:
                if fuzz.ratio(t, (u.title or "").lower()) >= 92:
                    dup = True
                    break
            if not dup:
                unique.append(rec)
        kept = unique
    except ImportError:
        pass

    existing_titles = set()
    keywords = (query.parsed_intent or {}).get("keywords") or []
    from .analysis import readable_text, extract_title
    for rec in kept:
        text = readable_text(rec)
        title = extract_title(rec, text)

        # STRUCTURED: JobPosting → title propre + evidence
        job = (rec.metadata or {}).get("job_posting")
        evidence = {}
        if job:
            jt = job.get("job_title") or ""
            co = (job.get("company") or {}).get("name") or ""
            if jt and co:
                title = f"{jt} @ {co}"
            elif jt:
                title = jt
            evidence = {"job_posting": job}
            locs = job.get("locations") or []
            if locs and isinstance(locs[0], dict) and locs[0].get("locality"):
                title = f"{title} · {locs[0]['locality']}"
        if title in existing_titles:
            continue
        existing_titles.add(title)
        text_lower = text.lower()
        matches = sum(1 for kw in keywords if kw in text_lower)
        relevance = min(100.0, 40.0 + matches * 10.0) if keywords else 60.0
        reliability = min(100.0, 40.0 + len(text) / 2000.0)
        availability = 100.0 if text else 50.0
        confidence = (
            "high" if relevance >= 80 and reliability >= 80
            else "medium" if relevance >= 60 else "low"
        )
        f = Finding.objects.create(
            query=query, title=title,
            summary=text[:50000],  # 50 KB safety cap (TextField = no DB limit)
            evidence=evidence,
            relevance_score=round(relevance, 1),
            reliability_score=round(reliability, 1),
            availability_score=round(availability, 1),
            confidence=confidence,
        )
        f.sources.add(rec)

    statuses = set(subtasks.values_list("status", flat=True))
    if statuses == {"success"}:
        query.status = "done"
    elif "success" in statuses:
        query.status = "partial"
    else:
        query.status = "failed"
    query.finished_at = timezone.now()
    query.save(update_fields=["status", "finished_at"])

    # Post-processing : rescoring + filtrage strict + fusion + catégories + conflits
    try:
        from .analysis import (
            categorize_finding, detect_conflicts, filter_low_relevance,
            fuse_facts, mark_conflicting_findings, rescore_findings,
        )
        detect_conflicts(query)
        rescore_findings(query)
        # ── Filtrage strict : supprime les findings trop faibles ──
        removed = filter_low_relevance(query)
        if removed:
            logger.info("Mode strict : %d finding(s) faible(s) supprimé(s)", removed)
        fuse_facts(query)
        mark_conflicting_findings(query)
        for f in query.findings.all():
            categorize_finding(f)
    except Exception as e:
        logger.info("post-processing skipped: %s", e)

    try:
        synthesize_findings.delay(str(query.pk))
    except Exception:
        pass


@shared_task(bind=True, max_retries=2, queue="rag")
def extract_entities_and_facts(self, source_record_id):
    from .analysis import extract_facts_from_record
    try:
        rec = SourceRecord.objects.get(pk=source_record_id)
    except SourceRecord.DoesNotExist:
        return
    try:
        extract_facts_from_record(rec)
    except Exception as e:
        logger.exception("Erreur extract_facts %s", source_record_id)


@shared_task(queue="rag")
def synthesize_findings(query_id):
    from .analysis import summarize_query
    try:
        q = SearchQuery.objects.get(pk=query_id)
    except SearchQuery.DoesNotExist:
        return
    try:
        summarize_query(q)
    except Exception as e:
        logger.exception("Erreur synthesis %s", query_id)
