"""Routeur Cognitif OmniScope — décision multi-moteurs + filtres + chiffrement."""
import re
from urllib.parse import urlparse

from .models import DomainKnowledge



# ═══════════════════════════════════════════════════════════════════
#  Domaines connus comme hostiles (anti-bot agressif, JS-only, etc.)
#  → protégés même si DomainKnowledge est vide (premier hit).
# ═══════════════════════════════════════════════════════════════════
KNOWN_PROTECTED_DOMAINS = {
    "linkedin.com", "www.linkedin.com",
    "twitter.com", "x.com", "www.twitter.com",
    "instagram.com", "www.instagram.com",
    "facebook.com", "www.facebook.com",
    "amazon.com", "www.amazon.com",
    "glassdoor.com", "www.glassdoor.com",
    "indeed.com", "www.indeed.com",
    "crunchbase.com", "www.crunchbase.com",
    "g2.com", "www.g2.com",
    "pinterest.com", "www.pinterest.com",
    "reddit.com", "www.reddit.com",
    "tiktok.com", "www.tiktok.com",
    "youtube.com", "www.youtube.com",
    "google.com", "www.google.com",
}

def _is_known_protected(domain):
    """True si le domaine (ou son parent) est dans la liste hard-coded."""
    if not domain:
        return False
    d = domain.lower().strip()
    if d.startswith("www."):
        d = d[4:]
    # match direct ou suffixe (ex: "fr.linkedin.com" → "linkedin.com")
    for known in KNOWN_PROTECTED_DOMAINS:
        if d == known or d.endswith("." + known.lstrip("www.")):
            return True
    return False


class Intent:
    def __init__(self, kind, target, keywords=None, is_ai_oriented=False, encrypted=False):
        self.kind = kind
        self.target = target
        self.keywords = keywords or []
        self.is_ai_oriented = is_ai_oriented
        self.encrypted = encrypted


class Decision:
    def __init__(self, engine, target, params, reason):
        self.engine = engine
        self.target = target
        self.params = params
        self.reason = reason


def parse_intent(raw_input, criteria=None):
    criteria = criteria or {}
    raw = (raw_input or "").strip()

    # Préfixes → engine
    prefixes = {
        "api:": "api", "file:": "file",
        "app:": "mobile_app", "github:": "github",
        "arxiv:": "arxiv", "rss:": "rss",
        "wiki:": "wikipedia", "wikipedia:": "wikipedia",
        "so:": "stackoverflow", "stackoverflow:": "stackoverflow",
        "embed:": "embedded", "ha:": "embedded",
        "youtube:": "youtube", "yt:": "youtube",
        "linkedin:": "linkedin", "li:": "linkedin",
        "twitter:": "twitter", "x:": "twitter", "tweet:": "twitter",
        "medium:": "medium",
        "reddit:": "reddit",
    }
    for prefix, kind in prefixes.items():
        if raw.startswith(prefix):
            return Intent(kind, raw[len(prefix):].strip())

    # DB : avec ou sans chiffrement
    if raw.startswith("db:"):
        target = raw[3:].strip()
        encrypted = False
        if target.startswith("ENC[") and target.endswith("]"):
            target = target[4:-1]
            encrypted = True
        elif target.startswith(("postgres://", "postgresql://", "mongodb://",
                                "mongodb+srv://", "redis://")):
            # Raw DB URL — sera encrypté par views._encrypt_db_target avant persistance.
            encrypted = True
        i = Intent("db", target)
        i.encrypted = encrypted
        return i

    if re.match(r"^https?://", raw):
        return Intent("url", raw, is_ai_oriented=bool(criteria.get("for_ai")))

    # Détection par mots-clés
    lower = raw.lower()
    if "github" in lower:
        return Intent("github", re.sub(r"(?i)github[:\s]+", "", raw).strip())
    if "arxiv" in lower or "paper" in lower or "publication" in lower:
        return Intent("arxiv", raw)
    if "wikipedia" in lower:
        return Intent("wikipedia", re.sub(r"(?i)wikipedia[:\s]+", "", raw).strip())
    if "stackoverflow" in lower or "stack overflow" in lower:
        return Intent("stackoverflow", raw)
    if "rss" in lower or "feed" in lower:
        return Intent("rss", re.sub(r"(?i)(rss|feed)[:\s]+", "", raw).strip())
    if any(k in lower for k in ("play store", "app store", "application mobile",
                                 "android", "ios")):
        return Intent("mobile_app", raw)

    words = re.findall(r"\b\w{4,}\b", lower)
    return Intent("question", raw, keywords=words[:10], is_ai_oriented=True)


# Mapping intent.kind → source_type (pour filtrage B4)
_KIND_TO_SOURCE = {
    "url": "web", "question": "web", "mobile_app": "app",
    "api": "api", "db": "db", "file": "file",
    "github": "github", "arxiv": "arxiv",
    "rss": "web", "wikipedia": "web", "stackoverflow": "web",
    "embedded": "app", "websearch": "web", "youtube": "web", "reddit": "web", "linkedin": "web", "twitter": "web", "medium": "web",
}


def decide(intent, criteria=None):
    criteria = criteria or {}
    decisions = []

    # B4 : filtrage par source_types
    allowed_sources = criteria.get("source_types") or []
    if allowed_sources:
        src_type = _KIND_TO_SOURCE.get(intent.kind, intent.kind)
        if src_type not in allowed_sources:
            return [Decision(
                "failed", intent.target, {},
                f"Type de source '{src_type}' exclu par les filtres",
            )]

    # Sources non-web directes
    if intent.kind == "db":
        return [Decision(
            "db", intent.target,
            {"encrypted": getattr(intent, "encrypted", False)},
            "Connecteur DB" + (" (chiffré)" if getattr(intent, "encrypted", False) else ""),
        )]

    if intent.kind in ("api", "file", "mobile_app", "github",
                       "arxiv", "rss", "wikipedia", "stackoverflow", "embedded",
                       "youtube", "reddit", "linkedin", "twitter", "medium"):
        return [Decision(intent.kind, intent.target, {},
                         f"Connecteur {intent.kind} détecté")]

    if intent.kind == "websearch":
        return [Decision("websearch", intent.target, {},
                         "Recherche web → Brave/DDG")]

    # Extraire le domaine
    if intent.kind == "url":
        domain = urlparse(intent.target).netloc
        first_target = intent.target
    else:
        domain = intent.target.strip().split()[0] if intent.target else ""
        if domain and "." not in domain:
            domain = ""
        first_target = f"https://{domain}" if domain else intent.target

    # Filtre whitelist domaines
    allowed_domains = criteria.get("domains") or []
    if allowed_domains and domain and domain not in allowed_domains:
        return [Decision("failed", first_target, {},
                         f"Domaine {domain} hors whitelist")]

    dk = None
    if domain:
        dk = DomainKnowledge.objects.filter(domain=domain).first()

    # Question libre sans domaine → websearch
    if intent.kind == "question" and not domain:
        decisions.append(Decision(
            "websearch", intent.target, {"max_results": 10},
            "Question libre → Brave/DDG pour générer les cibles",
        ))
        return decisions

    # Objectif IA → Crawl4AI (B4 : seulement si formats incluent markdown ou texte)
    formats = criteria.get("formats") or []
    if intent.is_ai_oriented and first_target:
        if not formats or "markdown" in formats or "html" in formats:
            decisions.append(Decision(
                "crawl4ai", first_target, {"format": "markdown"},
                "Objectif IA → Crawl4AI (Markdown propre)",
            ))
            return decisions

    # Domaine protégé (seed hard-coded OU DomainKnowledge >= 0.6) → furtivité
    protected_score = dk.protected_score if dk else 0.0
    if _is_known_protected(domain) and protected_score < 0.6:
        # Seed hard-coded sur Linkedin, Twitter, etc. → forcer furtivité
        protected_score = 0.85
        if dk:
            dk.protected_score = max(dk.protected_score, 0.85)
            dk.save(update_fields=["protected_score"])
    if protected_score >= 0.6:
        decisions.append(Decision(
            "stealth", first_target,
            {"escalation": ["curl_cffi", "playwright", "ai_agent"]},
            f"Domaine protégé ({protected_score:.2f}) → furtivité",
        ))
        return decisions

    # Domaine sain + profondeur → Scrapy
    if dk and dk.protected_score < 0.3 and criteria.get("depth", "standard") != "surface":
        decisions.append(Decision(
            "scrapy", domain or first_target,
            {"depth": criteria.get("depth", 2)},
            "Domaine sain + crawl profond → Scrapy",
        ))
        return decisions

    # Défaut → Crawlee
    decisions.append(Decision(
        "crawlee", first_target, {"adaptive": True},
        "Domaine inconnu → Crawlee adaptatif",
    ))
    return decisions
