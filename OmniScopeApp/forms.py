from django import forms
from .models import SearchQuery


class SearchQueryForm(forms.ModelForm):
    preset_question = forms.ChoiceField(
        required=False, widget=forms.Select(attrs={"class": "form-input"}),
        label="Question prédéfinie",
    )
    content_types = forms.MultipleChoiceField(
        required=False,
        choices=[
            ("text", "Texte"), ("images", "Images"), ("documents", "Documents"),
            ("tables", "Tableaux"), ("metadata", "Métadonnées"),
        ],
        widget=forms.CheckboxSelectMultiple, initial=["text"],
    )
    source_types = forms.MultipleChoiceField(
        required=False,
        choices=[
            ("web", "Web"), ("api", "API"), ("db", "Base de données"),
            ("file", "Fichier"), ("app", "Application"),
            ("github", "GitHub"), ("arxiv", "arXiv"),
        ],
        widget=forms.CheckboxSelectMultiple, initial=["web"],
    )
    period_from = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    period_to = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    domains = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            "class": "form-input",
            "placeholder": "example.com, api.github.com (séparés par virgule)",
        }),
        label="Domaines autorisés",
    )
    formats = forms.MultipleChoiceField(
        required=False,
        choices=[
            ("json", "JSON"), ("csv", "CSV"), ("pdf", "PDF"),
            ("html", "HTML"), ("markdown", "Markdown"),
        ],
        widget=forms.CheckboxSelectMultiple, initial=["html"],
    )
    depth = forms.ChoiceField(required=False, choices=[
        ("surface", "Surface (1 page)"),
        ("standard", "Standard (niveaux 2)"),
        ("deep", "Profond (niveaux 3+)"),
    ], initial="standard")
    relevance = forms.ChoiceField(required=False, choices=[
        ("loose", "Large"), ("medium", "Moyenne"), ("strict", "Stricte"),
    ], initial="medium")
    for_ai = forms.BooleanField(required=False, label="Préparer pour un LLM / RAG")
    max_cost_ms = forms.IntegerField(required=False, min_value=0,
                                      help_text="Budget CPU optionnel (ms)")

    class Meta:
        model = SearchQuery
        fields = ["raw_input"]
        widgets = {
            "raw_input": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "URL, site, question, préfixe (api:, db:, file:, app:, github:, arxiv:, search:)…",
                "class": "form-input",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import PresetQuestion
        self.fields["preset_question"].choices = [("", "— Aucune —")] + [
            (str(p.pk), f"[{p.get_category_display()}] {p.label}")
            for p in PresetQuestion.objects.filter(is_active=True)
        ]

    def clean_raw_input(self):
        v = (self.cleaned_data["raw_input"] or "").strip()
        if len(v) < 3:
            raise forms.ValidationError("La requête est trop courte (3 caractères min).")
        return v

    def cleaned_criteria(self):
        c = self.cleaned_data
        domains = [d.strip() for d in (c.get("domains") or "").split(",") if d.strip()]
        preset = None
        preset_id = c.get("preset_question")
        if preset_id:
            try:
                from .models import PresetQuestion
                preset = PresetQuestion.objects.get(pk=preset_id)
            except (PresetQuestion.DoesNotExist, ValueError):
                pass
        return {
            "content_types": c.get("content_types") or [],
            "source_types": c.get("source_types") or [],
            "period_from": str(c["period_from"]) if c.get("period_from") else None,
            "period_to": str(c["period_to"]) if c.get("period_to") else None,
            "domains": domains,
            "formats": c.get("formats") or [],
            "depth": c.get("depth") or "standard",
            "relevance": c.get("relevance") or "medium",
            "for_ai": bool(c.get("for_ai")),
            "max_cost_ms": c.get("max_cost_ms"),
            "preset_id": preset_id or None,
        }
