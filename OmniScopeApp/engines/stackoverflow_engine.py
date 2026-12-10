"""Connecteur StackExchange API."""
import json
import time

from .base import BaseEngine, CrawlResult


class StackOverflowEngine(BaseEngine):
    name = "stackoverflow"

    def run(self, target, params=None):
        start = time.time()
        site = (params or {}).get("site", "stackoverflow")
        url = "https://api.stackexchange.com/2.3/search/advanced"
        try:
            import httpx
            with httpx.Client(timeout=20) as c:
                r = c.get(url, params={
                    "order": "desc", "sort": "relevance",
                    "q": target, "site": site, "pagesize": 20,
                    "filter": "withbody",
                })
            data = r.json()
            items = data.get("items", [])
            payload = [
                {
                    "title": it.get("title", ""),
                    "link": it.get("link", ""),
                    "score": it.get("score", 0),
                    "is_answered": it.get("is_answered", False),
                    "tags": it.get("tags", []),
                }
                for it in items[:20]
            ]
            return CrawlResult(
                url=url, title=f"SO: {target}",
                content=json.dumps(payload, ensure_ascii=False),
                format="json", engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if items else "partial",
                metadata={"count": len(items), "site": site},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name,
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
