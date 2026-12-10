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