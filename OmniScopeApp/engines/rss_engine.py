"""Connecteur RSS/Atom via feedparser."""
import json
import time

from .base import BaseEngine, CrawlResult


class RSSEngine(BaseEngine):
    name = "rss"

    def run(self, target, params=None):
        start = time.time()
        url = target if target.startswith(("http://", "https://")) else f"https://{target}"
        try:
            import feedparser
            feed = feedparser.parse(url)
            entries = [
                {
                    "title": e.get("title", ""),
                    "link": e.get("link", ""),
                    "summary": (e.get("summary") or "")[:2000],
                    "published": e.get("published", ""),
                }
                for e in feed.entries[:50]
            ]
            return CrawlResult(
                url=url,
                title=feed.feed.get("title", url),
                content=json.dumps(entries, ensure_ascii=False),
                format="json", engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if entries else "partial",
                metadata={"count": len(entries), "feed_url": url},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name,
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
