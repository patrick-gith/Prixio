"""Rate limiting Redis/cache — pas de dépendance externe."""
import logging

logger = logging.getLogger(__name__)


def check_rate_limit(request, key_prefix, max_calls, window_seconds):
    """Retourne (ok, message). Fail-open si le cache est indisponible."""
    if request.user.is_authenticated:
        ident = f"user:{request.user.pk}"
    else:
        ident = f"ip:{request.META.get('REMOTE_ADDR', 'unknown')}"
    key = f"rl:{key_prefix}:{ident}"
    try:
        from django.core.cache import cache
        if cache.add(key, 1, timeout=window_seconds):
            count = 1
        else:
            count = cache.incr(key)
    except Exception as e:
        logger.debug("rate_limit cache error: %s", e)
        return True, ""  # fail open
    if count > max_calls:
        return False, f"Trop de requêtes ({count}/{max_calls} en {window_seconds}s). Réessayez plus tard."
    return True, ""
