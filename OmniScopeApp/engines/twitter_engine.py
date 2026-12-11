"""Connecteur Twitter/X via API v2 (fallback Nitter)."""
import json
import os
import time
from urllib.parse import quote

from .base import BaseEngine, CrawlResult


class TwitterEngine(BaseEngine):
    name = "twitter"

    def run(self, target, params=None):
        start = time.time()
        bearer = os.environ.get("TWITTER_BEARER_TOKEN", "")
        if bearer:
            return self._api_v2(target, bearer, start)
        return self._nitter_fallback(target, start)

    def _api_v2(self, target, bearer, start):
        try:
            import httpx
            url = "https://api.twitter.com/2/tweets/search/recent"
            with httpx.Client(timeout=20, headers={
                "Authorization": f"Bearer {bearer}",
            }) as c:
                r = c.get(url, params={
                    "query": target, "max_results": 20,
                    "tweet.fields": "created_at,public_metrics,author_id",
                })
            data = r.json()
            items = data.get("data", [])
            return CrawlResult(
                url="twitter://search", title=f"Twitter: {target}",
                content=json.dumps(items, ensure_ascii=False),
                format="json", engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if items else "partial",
                metadata={"count": len(items)},
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name,
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )

    def _nitter_fallback(self, target, start):
        """Fallback via instances Nitter publiques."""
        instances = [
            "https://nitter.net",
            "https://nitter.cz",
        ]
        try:
            import httpx
            from bs4 import BeautifulSoup
            for base in instances:
                try:
                    url = f"{base}/search?f=tweets&q={quote(target)}"
                    with httpx.Client(timeout=15, follow_redirects=True,
                                     headers={"User-Agent": "Mozilla/5.0"}) as c:
                        r = c.get(url)
                    if r.status_code != 200:
                        continue
                    soup = BeautifulSoup(r.text, "html.parser")
                    tweets = []
                    for item in soup.select(".timeline-item")[:20]:
                        content_el = item.select_one(".tweet-content")
                        if content_el:
                            tweets.append({
                                "content": content_el.get_text(strip=True),
                                "date": (item.select_one(".tweet-date a") or {}).get("title", "") if item.select_one(".tweet-date a") else "",
                            })
                    if tweets:
                        return CrawlResult(
                            url=url, title=f"Nitter: {target}",
                            content=json.dumps(tweets, ensure_ascii=False),
                            format="json", engine=self.name + "/nitter",
                            cost_ms=self._timeit(start),
                            status="success", metadata={"count": len(tweets), "instance": base},
                        )
                except Exception:
                    continue
            return CrawlResult(
                url=target, engine=self.name + "/nitter",
                cost_ms=self._timeit(start), status="blocked",
                error="Toutes les instances Nitter ont échoué",
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name + "/nitter",
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
