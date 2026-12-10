"""Recherche web via Brave Search API (fallback DuckDuckGo HTML)."""
import json
import os
import time
from urllib.parse import quote

from .base import BaseEngine, CrawlResult


class WebSearchEngine(BaseEngine):
    name = "websearch"

    def run(self, target, params=None):
        start = time.time()
        params = params or {}
        api_key = os.environ.get("BRAVE_SEARCH_API_KEY", "")
        if api_key:
            return self._brave(target, api_key, start)
        return self._ddg(target, start)

    def _brave(self, query, api_key, start):
        try:
            import httpx
            url = "https://api.search.brave.com/res/v1/web/search"
            headers = {"X-Subscription-Token": api_key, "Accept": "application/json"}
            with httpx.Client(timeout=20, headers=headers) as c:
                resp = c.get(url, params={"q": query, "count": 20})
            data = resp.json()
            results = data.get("web", {}).get("results", [])
            payload = [
                {"title": r.get("title"), "url": r.get("url"),
                 "description": r.get("description")}
                for r in results
            ]
            return CrawlResult(
                url="brave://search", title=f"Brave: {query}",
                content=json.dumps(payload, ensure_ascii=False),
                format="json", engine=self.name,
                cost_ms=self._timeit(start), status="success",
                metadata={"count": len(payload)},
            )
        except Exception as e:
            return CrawlResult(
                url=query, engine=self.name, cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )

    def _ddg(self, query, start):
        try:
            import httpx
            from bs4 import BeautifulSoup
            url = f"https://duckduckgo.com/html/?q={quote(query)}"
            with httpx.Client(timeout=20, headers={
                "User-Agent": "Mozilla/5.0 (compatible; OmniScope/1.0)",
            }) as c:
                resp = c.get(url)
            soup = BeautifulSoup(resp.text, "html.parser")
            results = []
            for a in soup.select(".result__a")[:20]:
                results.append({
                    "title": a.get_text(strip=True),
                    "url": a.get("href", ""),
                })
            return CrawlResult(
                url=url, title=f"DDG: {query}",
                content=json.dumps(results, ensure_ascii=False),
                format="json", engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if results else "partial",
                metadata={"count": len(results)},
            )
        except Exception as e:
            return CrawlResult(
                url=query, engine=self.name, cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )
