"""Métriques Prometheus pour OmniScope."""
try:
    from prometheus_client import Counter, Histogram, Gauge
    ENABLED = True
except ImportError:
    ENABLED = False
    Counter = Histogram = Gauge = None


if ENABLED:
    OMNI_QUERIES = Counter(
        "omni_queries_total", "Requêtes soumises", ["status"],
    )
    OMNI_SUBTASKS = Counter(
        "omni_subtasks_total", "Sous-tâches exécutées", ["engine", "status"],
    )
    OMNI_SUBTASK_DURATION = Histogram(
        "omni_subtask_duration_ms", "Durée des sous-tâches (ms)",
        ["engine"], buckets=[100, 500, 1000, 5000, 15000, 30000, 60000],
    )
    OMNI_FINDINGS = Counter(
        "omni_findings_total", "Findings créés", ["confidence"],
    )
    OMNI_CONFLICTS = Counter(
        "omni_conflicts_total", "Conflits détectés",
    )
    OMNI_DOMAINS_PROTECTED = Gauge(
        "omni_domains_protected", "Domaines avec score de protection > 0.6",
    )
else:
    class _Noop:
        def labels(self, *a, **kw): return self
        def inc(self, *a, **kw): pass
        def observe(self, *a, **kw): pass
        def set(self, *a, **kw): pass

    OMNI_QUERIES = _Noop()
    OMNI_SUBTASKS = _Noop()
    OMNI_SUBTASK_DURATION = _Noop()
    OMNI_FINDINGS = _Noop()
    OMNI_CONFLICTS = _Noop()
    OMNI_DOMAINS_PROTECTED = _Noop()
