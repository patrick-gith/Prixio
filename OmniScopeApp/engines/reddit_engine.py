"""Connecteur Reddit via l'API publique JSON (gratuit)."""
import json
import time
from urllib.parse import quote

from .base import BaseEngine, CrawlResult


class RedditEngine(BaseEngine):
    name = "reddit"

    def run(self, target, params=None):
        start = time.time()
        # target = "r/python" ou "search:python async"
        try:
            import httpx
            headers = {"User-Agent": "OmniScope/1.0"}
            if target.startswith("search:"):
                q = target[7:]
                url = f"https://www.reddit.com/search.json?q={quote(q)}&limit=25&sort=relevance"
            elif "/" in target:
                sub = target.replace("r/", "").lstrip("/")
                url = f"https://www.reddit.com/r/{sub}/top.json?limit=25&t=week"
            else:
                url = f"https://www.reddit.com/r/{target}/hot.json?limit=25"

            with httpx.Client(timeout=20, headers=headers, follow_redirects=True) as c:
                r = c.get(url)
            if r.status_code == 429:
                return CrawlResult(
                    url=url, engine=self.name,
                    cost_ms=self._timeit(start), status="blocked",
                    error="Reddit rate limit",
                )
            data = r.json()
            children = data.get("data", {}).get("children", [])
            payload = []
            for child in children:
                d = child.get("data", {})
                payload.append({
                    "title": d.get("title", ""),
                    "subreddit": d.get("subreddit", ""),
                    "score": d.get("score", 0),
                    "num_comments": d.get("num_comments", 0),
                    "url": d.get("url", ""),
                    "permalink": f"https://reddit.com{d.get('permalink', '')}",
                    "created_utc": d.get("created_utc"),
                    "selftext": (d.get("selftext") or "")[:500],
                })
            return CrawlResult(
                url=url, title=f"Reddit: {target}",
                content=json.dumps(payload, ensure_ascii=False),
                format="json", engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if payload else "partial",
                metadata={"count": len(payload)},
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name,
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
