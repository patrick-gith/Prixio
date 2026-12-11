"""Dédup sémantique légère basée sur embeddings hash.

Ne nécessite aucun modèle lourd : utilise un hash de tokens + TF-IDF simplifié
pour calculer la similarité cosinus. Portable, rapide, 384-dim.

Si sentence-transformers est installé plus tard, on bascule automatiquement.
"""
import hashlib
import logging
import math
import re
from collections import Counter

from .models import SourceEmbedding

logger = logging.getLogger(__name__)

STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "les", "des",
    "une", "que", "qui", "dans", "sur", "avec", "pour", "par", "pas",
    "est", "sont", "être", "avoir", "fait", "plus", "moins", "tout",
    "all", "any", "out", "into", "aux", "ses", "ces", "ils", "elles",
}

_DIM = 384


def _tokenize(text):
    return [w for w in re.findall(r"\w{3,}", (text or "").lower())
            if w not in STOPWORDS]


def _hash_embed(text):
    """Hash-based embedding : 384 dims, déterministe, portable."""
    vec = [0.0] * _DIM
    tokens = _tokenize(text)
    if not tokens:
        return vec
    counts = Counter(tokens)
    total = sum(counts.values())
    for tok, cnt in counts.items():
        # Hash → index + signe
        h = hashlib.md5(tok.encode()).digest()
        idx = int.from_bytes(h[:2], "big") % _DIM
        sign = 1.0 if h[2] % 2 == 0 else -1.0
        # TF log-normalisé
        vec[idx] += sign * (1.0 + math.log(cnt))
    # L2 normalization
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [round(x / norm, 6) for x in vec]


def _try_sentence_transformer():
    """Tente d'utiliser sentence-transformers si dispo."""
    try:
        from sentence_transformers import SentenceTransformer
        return SentenceTransformer("all-MiniLM-L6-v2")
    except Exception:
        return None


_MODEL = None
_MODEL_CHECKED = False


def _get_model():
    global _MODEL, _MODEL_CHECKED
    if _MODEL_CHECKED:
        return _MODEL
    _MODEL_CHECKED = True
    _MODEL = _try_sentence_transformer()
    if _MODEL is None:
        logger.info("sentence-transformers absent → hash-embed v1")
    return _MODEL


def embed_text(text):
    """Retourne (vector, model_name)."""
    model = _get_model()
    if model is not None:
        try:
            v = model.encode(text[:8000], normalize_embeddings=True).tolist()
            return v, "sentence-transformers/all-MiniLM-L6-v2"
        except Exception:
            pass
    return _hash_embed(text), "hash-embed-v1"


def cosine(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def store_embedding(source):
    """Calcule et stocke l'embedding d'un SourceRecord."""
    text = f"{source.title or ''}\n{(source.raw_content or '')[:8000]}"
    if not text.strip():
        return None
    vec, model_name = embed_text(text)
    emb, _ = SourceEmbedding.objects.update_or_create(
        source=source,
        defaults={"vector": vec, "model_name": model_name},
    )
    return emb


def is_semantic_duplicate(source, threshold=0.92):
    """Vérifie si `source` est sémantiquement dupliqué avec un SourceRecord
    déjà traité dans la même requête."""
    query = source.subtask.query
    try:
        new_emb = store_embedding(source)
    except Exception as e:
        logger.warning("embed failed: %s", e)
        return False, None
    if not new_emb or not new_emb.vector:
        return False, None

    query_sources = (
        SourceEmbedding.objects
        .filter(source__subtask__query=query)
        .exclude(source=source)
        .exclude(vector=[])
    )
    for old_emb in query_sources:
        sim = cosine(new_emb.vector, old_emb.vector)
        if sim >= threshold:
            return True, old_emb.source
    return False, None
