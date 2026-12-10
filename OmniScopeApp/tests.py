"""Tests d'intégration OmniScope."""
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings

from .models import DomainKnowledge, PresetQuestion
from .routing import decide, parse_intent


class RoutingTests(TestCase):
    def test_intent_url(self):
        i = parse_intent("https://example.com")
        self.assertEqual(i.kind, "url")

    def test_intent_api(self):
        i = parse_intent("api:https://api.example.com/v1/users")
        self.assertEqual(i.kind, "api")
        self.assertEqual(i.target, "https://api.example.com/v1/users")

    def test_intent_github(self):
        i = parse_intent("github:django/django")
        self.assertEqual(i.kind, "github")

    def test_intent_arxiv(self):
        i = parse_intent("arxiv:transformers")
        self.assertEqual(i.kind, "arxiv")

    def test_intent_mobile(self):
        i = parse_intent("app:com.instagram.android")
        self.assertEqual(i.kind, "mobile_app")

    def test_intent_question(self):
        i = parse_intent("Quel est le PIB de la RDC en 2024 ?")
        self.assertEqual(i.kind, "question")
        self.assertTrue(i.is_ai_oriented)

    def test_decision_protected_domain(self):
        DomainKnowledge.objects.create(domain="secure.example.com", protected_score=0.9)
        i = parse_intent("https://secure.example.com/page")
        decisions = decide(i, {})
        self.assertEqual(decisions[0].engine, "stealth")

    def test_decision_for_ai(self):
        i = parse_intent("https://example.com", {"for_ai": True})
        i.is_ai_oriented = True
        decisions = decide(i, {"for_ai": True})
        self.assertEqual(decisions[0].engine, "crawl4ai")


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class ViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("tester", password="test1234")
        self.client = Client()
        self.client.login(username="tester", password="test1234")

    def test_home_requires_login(self):
        c = Client()
        resp = c.get("/omni/")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login/", resp.url)

    def test_home_ok_when_logged_in(self):
        resp = self.client.get("/omni/")
        self.assertEqual(resp.status_code, 200)

    def test_preset_question(self):
        PresetQuestion.objects.create(
            category="veille", label="Tarifs Stripe",
            prompt_template="Compare les tarifs de {entity}",
        )
        resp = self.client.get("/omni/")
        self.assertContains(resp, "Tarifs Stripe")


class ModelsTests(TestCase):
    def test_fact_conflict_fields(self):
        from .models import SearchQuery, Fact
        user = User.objects.create_user("u2", password="x")
        q = SearchQuery.objects.create(user=user, raw_input="test")
        f1 = Fact.objects.create(query=q, entity="e", attribute="a", value="v1")
        f2 = Fact.objects.create(query=q, entity="e", attribute="a", value="v2")
        self.assertFalse(f1.is_conflict)
        self.assertEqual(f1.conflict_group, "")



# ═══════════════════════════════════════════════════════════════════
#  Tests engines (P3)
# ═══════════════════════════════════════════════════════════════════

from django.test import SimpleTestCase


class EngineRegistryTests(SimpleTestCase):
    def test_all_engines_registered(self):
        from OmniScopeApp.engines import ENGINES
        expected = [
            "crawlee", "scrapy", "crawl4ai", "stealth",
            "api", "db", "file", "mobile_app", "github", "arxiv",
            "websearch", "rss", "wikipedia", "stackoverflow", "embedded",
        ]
        for name in expected:
            self.assertIn(name, ENGINES, f"Engine {name} non enregistré")

    def test_unknown_engine_raises(self):
        from OmniScopeApp.engines import get_engine
        with self.assertRaises(ValueError):
            get_engine("does_not_exist")


class RoutingFilterTests(SimpleTestCase):
    def test_source_filter_blocks_db(self):
        from OmniScopeApp.routing import decide, parse_intent
        i = parse_intent("db:postgres://user:pass@host/db")
        decisions = decide(i, {"source_types": ["web"]})
        self.assertEqual(decisions[0].engine, "failed")

    def test_source_filter_allows_db(self):
        from OmniScopeApp.routing import decide, parse_intent
        i = parse_intent("db:postgres://user:pass@host/db")
        decisions = decide(i, {"source_types": ["db"]})
        self.assertEqual(decisions[0].engine, "db")
        self.assertTrue(decisions[0].params.get("encrypted"))


class CryptoTests(SimpleTestCase):
    def test_encrypt_decrypt_roundtrip(self):
        from OmniScopeApp.crypto import decrypt, encrypt, is_encrypted
        plain = "postgres://user:secret@host:5432/db"
        enc = encrypt(plain)
        self.assertTrue(is_encrypted(enc))
        self.assertEqual(decrypt(enc), plain)

    def test_decrypt_plaintext_returns_input(self):
        from OmniScopeApp.crypto import decrypt
        self.assertEqual(decrypt("plain text"), "plain text")


class RateLimitTests(TestCase):
    def test_rate_limit_blocks_after_threshold(self):
        from django.test import RequestFactory
        from OmniScopeApp.rate_limit import check_rate_limit

        rf = RequestFactory()
        req = rf.post("/omni/search/")
        req.user = User.objects.create_user("rltest", password="x")
        req.META["REMOTE_ADDR"] = "127.0.0.1"

        # 3 appels OK, 4e bloqué
        for _ in range(3):
            ok, _ = check_rate_limit(req, "test_rl", 3, 60)
            self.assertTrue(ok)
        ok, msg = check_rate_limit(req, "test_rl", 3, 60)
        self.assertFalse(ok)
        self.assertIn("Trop", msg)


class PresetQuestionTests(TestCase):
    def test_preset_detail_endpoint(self):
        from .models import PresetQuestion
        u = User.objects.create_user("ptest", password="x")
        self.client.login(username="ptest", password="x")
        p = PresetQuestion.objects.create(
            category="veille", label="Tarifs", prompt_template="Compare {entity}",
        )
        resp = self.client.get(f"/omni/preset/{p.pk}/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["label"], "Tarifs")
        self.assertEqual(data["prompt_template"], "Compare {entity}")
