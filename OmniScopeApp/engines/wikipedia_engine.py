"""Connecteur Wikipedia REST API."""
import json
import time
from urllib.parse import quote

from .base import BaseEngine, CrawlResult


class WikipediaEngine(BaseEngine):
    name = "wikipedia"

    def run(self, target, params=None):
        start = time.time()
        lang = (params or {}).get("lang", "fr")
        slug = quote(target.replace(" ", "_"), safe="")
        url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{slug}"
        try:
            import httpx
            with httpx.Client(timeout=15, headers={"User-Agent": "OmniScope/1.0"}) as c:
                r = c.get(url)
            if r.status_code == 404:
                return CrawlResult(
                    url=url, engine=self.name,
                    cost_ms=self._timeit(start), status="not_found",
                    error="Page Wikipedia introuvable",
                )
            data = r.json()
            return CrawlResult(
                url=url,
                title=data.get("title", target),
                content=json.dumps(data, ensure_ascii=False),
                format="json", engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if r.status_code < 400 else "partial",
                metadata={"status_code": r.status_code, "lang": lang},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name,
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
