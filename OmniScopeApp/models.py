import uuid

from django.contrib.auth.models import User
from django.db import models


class SearchQuery(models.Model):
    """Une intention de recherche soumise par l'utilisateur."""

    STATUS_CHOICES = [
        ("pending", "En attente"),
        ("running", "En cours"),
        ("done", "Terminé"),
        ("partial", "Partiel"),
        ("failed", "Échec"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="omni_queries",
        null=True, blank=True,
    )
    raw_input = models.TextField(help_text="URL, question, ou identifiant de source")
    parsed_intent = models.JSONField(default=dict, blank=True)
    criteria = models.JSONField(default=dict, blank=True)
    strategy = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Requête OmniScope"
        verbose_name_plural = "Requêtes OmniScope"

    def __str__(self):
        return f"{self.raw_input[:60]} ({self.status})"


class SubTask(models.Model):
    """Une unité de collecte confiée à un moteur spécifique."""

    ENGINE_CHOICES = [
        ("crawlee", "Crawlee Adaptatif"),
        ("scrapy", "Scrapy + spider-rs"),
        ("crawl4ai", "Crawl4AI"),
        ("stealth", "Chaîne de furtivité"),
        ("api", "Connecteur API"),
        ("db", "Connecteur DB"),
        ("file", "Import fichier"),
    ]
    STATUS_CHOICES = [
        ("pending", "En attente"),
        ("running", "En cours"),
        ("success", "Succès"),
        ("partial", "Partiel"),
        ("blocked", "Bloqué"),
        ("timeout", "Timeout"),
        ("not_found", "Introuvable"),
        ("failed", "Échec"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    query = models.ForeignKey(
        SearchQuery, on_delete=models.CASCADE, related_name="subtasks",
    )
    engine = models.CharField(max_length=30, choices=ENGINE_CHOICES)
    target = models.TextField()
    params = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    cost_ms = models.IntegerField(default=0)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.engine} → {self.target[:60]}"


class SourceRecord(models.Model):
    """Un contenu brut collecté par un SubTask."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subtask = models.ForeignKey(
        SubTask, on_delete=models.CASCADE, related_name="records",
    )
    url = models.TextField(blank=True)
    title = models.TextField(blank=True)
    content_hash = models.CharField(max_length=64, db_index=True)
    raw_content = models.TextField(blank=True)
    raw_ref = models.CharField(max_length=255, blank=True)
    format = models.CharField(max_length=20, default="html")
    engine_used = models.CharField(max_length=40, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    collected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["content_hash"])]


class Finding(models.Model):
    """Un résultat consolidé présenté à l'utilisateur."""

    CONFIDENCE_CHOICES = [
        ("high", "Haute"),
        ("medium", "Moyenne"),
        ("low", "Basse"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    query = models.ForeignKey(
        SearchQuery, on_delete=models.CASCADE, related_name="findings",
    )
    title = models.TextField()
    summary = models.TextField(blank=True)
    category = models.CharField(max_length=100, blank=True)
    sources = models.ManyToManyField(SourceRecord, related_name="findings", blank=True)
    evidence = models.JSONField(default=dict, blank=True)
    relevance_score = models.FloatField(default=0.0)
    reliability_score = models.FloatField(default=0.0)
    availability_score = models.FloatField(default=0.0)
    confidence = models.CharField(
        max_length=10, choices=CONFIDENCE_CHOICES, default="medium",
    )
    is_conflict = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-relevance_score", "-reliability_score"]

    def __str__(self):
        return self.title[:80]

    @property
    def confidence_color(self):
        return {"high": "success", "medium": "warning", "low": "danger"}.get(
            self.confidence, "warning"
        )

    @property
    def job_posting(self):
        """Retourne le dict JobPosting (si présent dans evidence)."""
        return (self.evidence or {}).get("job_posting") or {}


class DomainKnowledge(models.Model):
    """Base de connaissances par domaine — alimente le routeur cognitif."""

    domain = models.CharField(max_length=255, unique=True, db_index=True)
    engine_success_rate = models.JSONField(default=dict, blank=True)
    avg_cost = models.JSONField(default=dict, blank=True)
    protected_score = models.FloatField(
        default=0.0, help_text="0 = non protégé, 1 = très protégé",
    )
    last_blocked_at = models.DateTimeField(null=True, blank=True)
    last_change_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-protected_score"]

    def __str__(self):
        return f"{self.domain} (protégé: {self.protected_score:.2f})"

# ═══════════════════════════════════════════════════════════════════
#  P1 — FAITS STRUCTURÉS ET CONFLITS
# ═══════════════════════════════════════════════════════════════════

class Fact(models.Model):
    """Un fait extrait d'une ou plusieurs sources, avec détection de conflit."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    query = models.ForeignKey(
        SearchQuery, on_delete=models.CASCADE, related_name="facts",
    )
    entity = models.CharField(max_length=255, db_index=True)
    attribute = models.CharField(max_length=255, db_index=True)
    value = models.TextField()
    confidence = models.FloatField(default=0.5)
    is_conflict = models.BooleanField(default=False)
    conflict_group = models.CharField(max_length=64, blank=True, db_index=True)
    extracted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-confidence"]
        indexes = [
            models.Index(fields=["query", "entity", "attribute"]),
            models.Index(fields=["conflict_group"]),
        ]

    def __str__(self):
        return f"{self.entity}.{self.attribute} = {self.value[:50]}"


class FactSource(models.Model):
    fact = models.ForeignKey(Fact, on_delete=models.CASCADE, related_name="fact_sources")
    source = models.ForeignKey(
        SourceRecord, on_delete=models.CASCADE, related_name="fact_sources",
    )
    snippet = models.TextField(blank=True)
    weight = models.FloatField(default=1.0)

    class Meta:
        unique_together = [("fact", "source")]


# ═══════════════════════════════════════════════════════════════════
#  P4 — QUESTIONS PRÉDÉFINIES
# ═══════════════════════════════════════════════════════════════════

class PresetQuestion(models.Model):
    """Question prédéfinie par catégorie — affichée dans l'UI."""
    CATEGORY_CHOICES = [
        ("veille", "Veille concurrentielle"),
        ("conformite", "Conformité"),
        ("recherche", "Recherche académique"),
        ("due_diligence", "Due diligence technique"),
        ("general", "Général"),
    ]
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default="general")
    label = models.CharField(max_length=200)
    prompt_template = models.TextField(
        help_text="Utilisez {entity} comme placeholder.",
    )
    default_criteria = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ["category", "order", "label"]

    def __str__(self):
        return f"[{self.category}] {self.label}"


# ═══════════════════════════════════════════════════════════════════
#  P1 — AUTORITÉ DE DOMAINE (cache)
# ═══════════════════════════════════════════════════════════════════

class DomainAuthority(models.Model):
    domain = models.CharField(max_length=255, unique=True, db_index=True)
    score = models.FloatField(default=0.5)
    tld = models.CharField(max_length=20, blank=True)
    is_https = models.BooleanField(default=True)
    has_www = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-score"]
        verbose_name = "Autorité de domaine"
        verbose_name_plural = "Autorités de domaine"

    def __str__(self):
        return f"{self.domain} ({self.score:.2f})"


# ═══════════════════════════════════════════════════════════════════
#  ALERTES — enregistrement des critères pour surveillance continue
# ═══════════════════════════════════════════════════════════════════

class Alert(models.Model):
    """Alerte basée sur les critères d'une SearchQuery existante."""

    FREQUENCY_CHOICES = [
        ("hourly", "Toutes les heures"),
        ("daily", "Quotidien"),
        ("weekly", "Hebdomadaire"),
        ("manual", "Manuel uniquement"),
    ]
    CHANNEL_CHOICES = [
        ("email", "Email"),
        ("telegram", "Telegram"),
        ("webhook", "Webhook"),
        ("inapp", "In-app"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="omni_alerts",
    )
    source_query = models.ForeignKey(
        SearchQuery, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="alerts",
        help_text="Requête dont les critères sont réutilisés",
    )
    name = models.CharField(max_length=200)
    # Critères figés au moment de la création (pour robustesse)
    criteria = models.JSONField(default=dict, blank=True)
    # Critères utilisateur pour déclencher une notification
    min_relevance = models.FloatField(default=70.0)
    min_reliability = models.FloatField(default=60.0)
    only_conflicts = models.BooleanField(default=False)
    frequency = models.CharField(
        max_length=10, choices=FREQUENCY_CHOICES, default="daily",
    )
    channel = models.CharField(
        max_length=10, choices=CHANNEL_CHOICES, default="inapp",
    )
    channel_config = models.JSONField(
        default=dict, blank=True,
        help_text="Ex: {'email': 'x@y.z'} ou {'telegram': '123456'}",
    )
    is_active = models.BooleanField(default=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    last_findings_hash = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Alerte OmniScope"
        verbose_name_plural = "Alertes OmniScope"
        indexes = [
            models.Index(fields=["is_active", "frequency"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.frequency}, {self.channel})"


class AlertNotification(models.Model):
    """Historique des déclenchements d'alerte."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    alert = models.ForeignKey(
        Alert, on_delete=models.CASCADE, related_name="notifications",
    )
    new_findings_count = models.IntegerField(default=0)
    conflicts_count = models.IntegerField(default=0)
    payload = models.JSONField(default=dict, blank=True)
    sent_at = models.DateTimeField(auto_now_add=True)
    channel = models.CharField(max_length=10)
    success = models.BooleanField(default=True)
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ["-sent_at"]

    def __str__(self):
        return f"{self.alert.name} → {self.new_findings_count} nouveaux"


# ═══════════════════════════════════════════════════════════════════
#  DÉDUP SÉMANTIQUE via embeddings (pgvector optionnel)
# ═══════════════════════════════════════════════════════════════════

class SourceEmbedding(models.Model):
    """Embedding vectoriel d'un SourceRecord — pour dédup sémantique.

    Fallback : stocke l'embedding en JSON si pgvector n'est pas installé.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.OneToOneField(
        SourceRecord, on_delete=models.CASCADE, related_name="embedding",
    )
    # Format portable : liste de floats (384 dims pour all-MiniLM-L6-v2)
    vector = models.JSONField(default=list)
    model_name = models.CharField(max_length=50, default="hash-embed-v1")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Embedding de source"
        verbose_name_plural = "Embeddings de sources"


