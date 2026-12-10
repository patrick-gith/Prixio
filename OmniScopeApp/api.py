"""API REST OmniScope — dégradation gracieuse si DRF absent."""
try:
    from rest_framework import permissions, serializers, viewsets
    DRF_AVAILABLE = True
except ImportError:
    DRF_AVAILABLE = False
    permissions = serializers = viewsets = None

from .models import Finding, SearchQuery
from .tasks import run_search


if DRF_AVAILABLE:

    class SearchQuerySerializer(serializers.ModelSerializer):
        class Meta:
            model = SearchQuery
            fields = [
                "id", "raw_input", "criteria", "strategy", "status",
                "created_at", "started_at", "finished_at",
            ]
            read_only_fields = [
                "id", "status", "strategy", "created_at",
                "started_at", "finished_at",
            ]

    class FindingSerializer(serializers.ModelSerializer):
        sources = serializers.SerializerMethodField()

        class Meta:
            model = Finding
            fields = [
                "id", "title", "summary", "relevance_score",
                "reliability_score", "availability_score",
                "confidence", "sources", "created_at",
            ]

        def get_sources(self, obj):
            return [{"url": s.url, "title": s.title} for s in obj.sources.all()[:5]]

    class QueryViewSet(viewsets.ModelViewSet):
        serializer_class = SearchQuerySerializer
        permission_classes = [permissions.IsAuthenticated]

        def get_queryset(self):
            return SearchQuery.objects.filter(user=self.request.user)

        def perform_create(self, serializer):
            q = serializer.save(user=self.request.user)
            run_search.delay(str(q.pk))

    class FindingViewSet(viewsets.ReadOnlyModelViewSet):
        serializer_class = FindingSerializer
        permission_classes = [permissions.IsAuthenticated]

        def get_queryset(self):
            qs = Finding.objects.filter(query__user=self.request.user)
            query_id = self.request.query_params.get("query")
            if query_id:
                qs = qs.filter(query_id=query_id)
            return qs

else:
    QueryViewSet = None
    FindingViewSet = None
