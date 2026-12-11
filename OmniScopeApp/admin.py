from django.contrib import admin

from .models import (
    DomainKnowledge,
    Finding,
    SearchQuery,
    SourceRecord,
    SubTask,
)


@admin.register(SearchQuery)
class SearchQueryAdmin(admin.ModelAdmin):
    list_display = ("raw_input", "status", "user", "created_at")
    list_filter = ("status",)
    search_fields = ("raw_input",)
    readonly_fields = ("id", "created_at", "started_at", "finished_at")


@admin.register(SubTask)
class SubTaskAdmin(admin.ModelAdmin):
    list_display = ("engine", "target", "status", "cost_ms", "created_at")
    list_filter = ("engine", "status")


@admin.register(SourceRecord)
class SourceRecordAdmin(admin.ModelAdmin):
    list_display = ("url", "title", "format", "engine_used", "collected_at")
    search_fields = ("url", "title")


@admin.register(Finding)
class FindingAdmin(admin.ModelAdmin):
    list_display = (
        "title", "confidence",
        "relevance_score", "reliability_score", "availability_score",
    )
    list_filter = ("confidence",)


@admin.register(DomainKnowledge)
class DomainKnowledgeAdmin(admin.ModelAdmin):
    list_display = ("domain", "protected_score", "last_blocked_at", "updated_at")
    search_fields = ("domain",)

# ═══════════════════════════════════════════════════════════════════
#  ALERTES
# ═══════════════════════════════════════════════════════════════════

from .models import Alert, AlertNotification, SourceEmbedding


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "frequency", "channel", "is_active", "last_checked_at")
    list_filter = ("is_active", "frequency", "channel")
    search_fields = ("name", "user__username")
    readonly_fields = ("id", "created_at", "last_checked_at", "last_findings_hash")


@admin.register(AlertNotification)
class AlertNotificationAdmin(admin.ModelAdmin):
    list_display = ("alert", "sent_at", "channel", "new_findings_count", "success")
    list_filter = ("channel", "success")
    readonly_fields = ("id", "sent_at")


@admin.register(SourceEmbedding)
class SourceEmbeddingAdmin(admin.ModelAdmin):
    list_display = ("source", "model_name", "created_at")
    list_filter = ("model_name",)
    readonly_fields = ("id", "created_at")
