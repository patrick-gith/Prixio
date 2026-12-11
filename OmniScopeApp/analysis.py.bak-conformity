"""Analyse : extraction LLM, dédup sémantique, scoring, autorité, fusion."""
import json
import logging
import re
from collections import defaultdict
from urllib.parse import urlparse

from .models import DomainAuthority, Fact, FactSource

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════
#  LLM CLIENT (identique)
# ═══════════════════════════════════════════════════════════════════

def _llm_client():
    try:
        import openai
        from django.conf import settings
    except ImportError:
        return None
    api_key = (getattr(settings, "GROQ_API_KEY", "")
               or getattr(settings, "OPENAI_API_KEY", "") or "")
    if not api_key:
        return None
    base_url = getattr(settings, "LLM_BASE_URL", "") or None
    kwargs = {"api_key": api_key}
    if base_url:
        kwargs["base_url"] = base_url
    return openai.OpenAI(**kwargs)


def _llm_extract(content, keywords):
    client = _llm_client()
    if not client:
        return []
    from django.conf import settings
    model = getattr(settings, "LLM_MODEL", "gpt-4o-mini")
    focus = ", ".join(keywords[:8]) if keywords else "all factual claims"
    prompt = (
        "Extract structured facts from the following text. "
        'Output JSON {"facts": [{"entity","attribute","value","confidence"}]}. '
        f"Focus: {focus}.\n\nTEXT:\n{content[:6000]}\n\nJSON:"
    )
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            response_format={"type": "json_object"},
        )
        data = json.loads(resp.choices[0].message.content)
        return data.get("facts", data) if isinstance(data, dict) else data
    except Exception as e:
        logger.warning("LLM extraction failed: %s", e)
        return []


def _regex_extract(content):
    facts = []
    for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*(?:€|EUR|euros?)", content, re.I):
        facts.append({"entity": "amount", "attribute": "price_eur",
                      "value": m.group(1).replace(",", "."), "confidence": 0.6})
    for m in re.finditer(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b", content):
        facts.append({"entity": "date", "attribute": "mentioned_date",
                      "value": m.group(1), "confidence": 0.5})
    for m in re.finditer(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+)+)\b", content):
        facts.append({"entity": m.group(1), "attribute": "mentioned_entity",
                      "value": m.group(1), "confidence": 0.4})
    return facts


# ═══════════════════════════════════════════════════════════════════
#  EXTRACTION DE FAITS (enrichie avec tableaux)
# ═══════════════════════════════════════════════════════════════════

def extract_facts_from_record(rec):
    query = rec.subtask.query
    keywords = (query.parsed_intent or {}).get("keywords") or []
    content = rec.raw_content or ""
    if not content:
        return

    # 1. Faits génériques (LLM ou regex)
    raw_facts = _llm_extract(content, keywords) or _regex_extract(content)

    # 2. Faits extraits des tableaux HTML
    tables = (rec.metadata or {}).get("tables") or []
    for table in tables[:10]:
        headers = table.get("headers") or []
        for row in (table.get("rows") or [])[:20]:
            for i, cell in enumerate(row):
                if i >= len(headers):
                    break
                if not cell or len(cell) > 500:
                    continue
                raw_facts.append({
                    "entity": str(table.get("title") or "table_row")[:200],
                    "attribute": headers[i][:200],
                    "value": cell[:500],
                    "confidence": 0.7,
                })

    # 3. Faits extraits du JSON-LD
    for blob in (rec.metadata or {}).get("json_ld") or []:
        if isinstance(blob, dict) and blob.get("@type"):
            raw_facts.append({
                "entity": str(blob.get("name") or blob.get("@type"))[:200],
                "attribute": "schema_type",
                "value": str(blob.get("@type"))[:200],
                "confidence": 0.8,
            })

    for f in raw_facts[:60]:
        if not isinstance(f, dict):
            continue
        entity = str(f.get("entity", "")).strip()[:255]
        attribute = str(f.get("attribute", "")).strip()[:255]
        value = str(f.get("value", "")).strip()
        if not entity or not attribute or not value:
            continue
        try:
            confidence = float(f.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5
        fact = Fact.objects.create(
            query=query, entity=entity, attribute=attribute,
            value=value[:2000], confidence=confidence,
        )
        FactSource.objects.get_or_create(
            fact=fact, source=rec,
            defaults={"snippet": (content or "")[:300]},
        )

    detect_conflicts(query)


# ═══════════════════════════════════════════════════════════════════
#  DÉTECTION ET FUSION DE CONFLITS
# ═══════════════════════════════════════════════════════════════════

def detect_conflicts(query):
    """Marque is_conflict=True quand plusieurs valeurs coexistent."""
    grouped = defaultdict(list)
    for fact in query.facts.all():
        key = (fact.entity.lower().strip(), fact.attribute.lower().strip())
        grouped[key].append(fact)
    for (entity, attribute), facts in grouped.items():
        values = {f.value.strip().lower() for f in facts}
        if len(values) <= 1:
            continue
        group_key = f"{entity}:{attribute}"[:64]
        for f in facts:
            f.is_conflict = True
            f.conflict_group = group_key
            f.save(update_fields=["is_conflict", "conflict_group"])


def fuse_facts(query):
    """Fusionne les faits concordants (RapidFuzz >= 0.9) en gardant tous les liens."""
    try:
        from rapidfuzz import fuzz
    except ImportError:
        return
    grouped = defaultdict(list)
    for fact in query.facts.all():
        grouped[(fact.entity.lower(), fact.attribute.lower())].append(fact)

    for (entity, attr), facts in grouped.items():
        if len(facts) < 2:
            continue
        merged = []
        for fact in facts:
            placed = False
            for group in merged:
                if fuzz.ratio(fact.value.lower(), group[0].value.lower()) >= 90:
                    group.append(fact)
                    placed = True
                    break
            if not placed:
                merged.append([fact])
        # On garde le premier de chaque groupe, et on consolide la confiance
        for group in merged:
            if len(group) > 1:
                head = group[0]
                avg = sum(f.confidence for f in group) / len(group)
                head.confidence = round(min(0.99, avg + 0.05 * len(group)), 3)
                head.save(update_fields=["confidence"])
                for dup in group[1:]:
                    # Réattache les sources, puis supprime le doublon
                    for fs in dup.fact_sources.all():
                        FactSource.objects.get_or_create(
                            fact=head, source=fs.source,
                            defaults={"snippet": fs.snippet, "weight": fs.weight},
                        )
                    dup.delete()


# ═══════════════════════════════════════════════════════════════════
#  SCORING : BM25-hybride + autorité
# ═══════════════════════════════════════════════════════════════════

_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "les", "des",
    "une", "que", "qui", "dans", "sur", "avec", "pour", "par", "pas",
}


def _tokenize(text):
    return [w for w in re.findall(r"\w{3,}", (text or "").lower())
            if w not in _STOPWORDS]


def rescore_findings(query):
    """Recalcule pertinence et fiabilité avec RapidFuzz + autorité domaine."""
    try:
        from rapidfuzz import fuzz
    except ImportError:
        return

    keywords = (query.parsed_intent or {}).get("keywords") or []
    query_text = query.raw_input or ""
    query_tokens = set(_tokenize(query_text))

    for f in query.findings.all():
        # Pertinence : hybrid RapidFuzz + keyword match
        haystack = f"{f.title or ''} {f.summary or ''}"
        fuzz_score = fuzz.partial_ratio(query_text.lower(), haystack.lower())
        kw_matches = sum(1 for kw in keywords if kw.lower() in haystack.lower())
        kw_score = min(100, 30 + kw_matches * 15) if keywords else 50
        overlap = len(query_tokens & set(_tokenize(haystack)))
        overlap_score = min(100, 20 + overlap * 10)
        relevance = 0.5 * fuzz_score + 0.3 * kw_score + 0.2 * overlap_score

        # Fiabilité : autorité du domaine source
        reliability_parts = []
        for src in f.sources.all()[:5]:
            try:
                domain = urlparse(src.url or "").netloc
            except Exception:
                domain = ""
            if not domain:
                continue
            auth = compute_authority(domain)
            reliability_parts.append(auth * 100)
        reliability = (
            sum(reliability_parts) / len(reliability_parts)
            if reliability_parts else 50.0
        )

        # Disponibilité : ratio sources non vides
        srcs = list(f.sources.all())
        availability = (
            100.0 * sum(1 for s in srcs if s.raw_content) / len(srcs)
            if srcs else 50.0
        )

        f.relevance_score = round(min(100, relevance), 1)
        f.reliability_score = round(reliability, 1)
        f.availability_score = round(availability, 1)

        if f.relevance_score >= 75 and f.reliability_score >= 70:
            f.confidence = "high"
        elif f.relevance_score >= 50:
            f.confidence = "medium"
        else:
            f.confidence = "low"
        f.save(update_fields=[
            "relevance_score", "reliability_score",
            "availability_score", "confidence",
        ])


_TLD_SCORES = {
    "gov": 1.0, "edu": 0.95, "mil": 0.95, "int": 0.9,
    "org": 0.75, "com": 0.7, "net": 0.7, "io": 0.65,
    "fr": 0.65, "de": 0.65, "uk": 0.65, "eu": 0.6,
    "co": 0.6, "info": 0.5, "xyz": 0.3, "top": 0.3,
}


def compute_authority(domain):
    """Heuristique simple + cache dans DomainAuthority."""
    if not domain:
        return 0.3

    cached = DomainAuthority.objects.filter(domain=domain).first()
    if cached:
        return cached.score

    score = 0.5
    parts = domain.lower().split(".")
    tld = parts[-1] if parts else ""
    score += (_TLD_SCORES.get(tld, 0.4) - 0.5) * 0.4

    # Sous-domaine www = généralement plus établi
    if domain.startswith("www."):
        score += 0.05
    # Domaine très court = souvent grand acteur
    base = parts[-2] if len(parts) >= 2 else parts[0]
    if len(base) <= 6:
        score += 0.05
    # Trop de sous-domaines = suspect
    if len(parts) > 4:
        score -= 0.1

    score = max(0.05, min(0.99, score))
    DomainAuthority.objects.update_or_create(
        domain=domain,
        defaults={"score": round(score, 3), "tld": tld,
                  "is_https": True, "has_www": domain.startswith("www.")},
    )
    return score


# ═══════════════════════════════════════════════════════════════════
#  SYNTHÈSE (identique + léger enrichissement)
# ═══════════════════════════════════════════════════════════════════

def summarize_query(query):
    findings = list(query.findings.all()[:20])
    facts = list(query.facts.filter(is_conflict=False)[:30])
    conflicts = list(query.facts.filter(is_conflict=True)[:10])

    if not findings and not facts:
        return

    findings_block = "\n".join(
        f"- [{i+1}] {f.title} (score {f.relevance_score:.0f}/100) : "
        f"{(f.summary or '')[:200]}"
        for i, f in enumerate(findings)
    )
    facts_block = "\n".join(
        f"- {fa.entity}.{fa.attribute} = {fa.value} (confiance {fa.confidence:.0%})"
        for fa in facts
    )
    conflicts_block = "\n".join(
        f"- CONFLIT {fa.entity}.{fa.attribute} = {fa.value}"
        for fa in conflicts
    )

    client = _llm_client()
    synthesis = ""
    if client:
        from django.conf import settings
        model = getattr(settings, "LLM_MODEL", "gpt-4o-mini")
        prompt = (
            "Tu es un analyste. Produis une synthèse en 5-8 phrases maximum, "
            "en citant les sources par leur numéro entre crochets [1], [2]. "
            "N'invente rien.\n\n"
            f"REQUÊTE : {query.raw_input}\n\n"
            f"RÉSULTATS :\n{findings_block}\n\n"
            f"FAITS :\n{facts_block}\n\n"
            f"CONFLITS :\n{conflicts_block or '(aucun)'}\n\n"
            "SYNTHÈSE :"
        )
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
            )
            synthesis = resp.choices[0].message.content.strip()
        except Exception as e:
            logger.warning("LLM synthesis failed: %s", e)

    if not synthesis:
        parts = [f"{len(findings)} résultat(s) analysés."]
        if conflicts:
            parts.append(f"{len(conflicts)} conflit(s) détecté(s).")
        synthesis = " ".join(parts)

    strat = dict(query.strategy or {})
    strat["synthesis"] = synthesis
    strat["synthesis_generated_at"] = str(query.finished_at or "")
    query.strategy = strat
    query.save(update_fields=["strategy"])


# ═══════════════════════════════════════════════════════════════════
#  B2 — Catégorisation des Findings
# ═══════════════════════════════════════════════════════════════════

def categorize_finding(finding):
    """Assigne une catégorie basée sur les mots-clés du titre + résumé."""
    cats = {
        "prix": ("prix", "tarif", "price", "cost", "€", "$", "eur"),
        "actualite": ("news", "actualité", "annonce", "release", "communiqué"),
        "documentation": ("doc", "api", "référence", "readme", "wiki", "tutorial"),
        "technique": ("code", "github", "python", "django", "framework", "library"),
        "recherche": ("arxiv", "paper", "publication", "étude", "recherche"),
        "commercial": ("stripe", "adyen", "payplug", "tarif", "plan", "pricing"),
    }
    text = ((finding.title or "") + " " + (finding.summary or "")).lower()
    best_cat, best_hits = "autre", 0
    for cat, kws in cats.items():
        hits = sum(1 for kw in kws if kw in text)
        if hits > best_hits:
            best_hits = hits
            best_cat = cat
    finding.category = best_cat
    finding.save(update_fields=["category"])


# ═══════════════════════════════════════════════════════════════════
#  B3 — Marquage des Findings en conflit
# ═══════════════════════════════════════════════════════════════════

def mark_conflicting_findings(query):
    """Marque is_conflict=True sur les findings dont les sources participent à un conflit."""
    detect_conflicts(query)
    try:
        from .models import FactSource
        conflict_source_ids = set(
            FactSource.objects.filter(
                fact__query=query, fact__is_conflict=True,
            ).values_list("source_id", flat=True)
        )
    except Exception:
        return
    if not conflict_source_ids:
        return
    for f in query.findings.all():
        source_ids = set(f.sources.values_list("id", flat=True))
        if source_ids & conflict_source_ids:
            f.is_conflict = True
            f.save(update_fields=["is_conflict"])
