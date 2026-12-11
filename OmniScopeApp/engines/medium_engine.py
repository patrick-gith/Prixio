"""Connecteur Medium via RSS."""
import json
import time
from urllib.parse import quote

from .base import BaseEngine, CrawlResult


class MediumEngine(BaseEngine):
    name = "medium"

    def run(self, target, params=None):
        start = time.time()
        # target = "@username" ou "tag/tag-name" ou "search:query"
        try:
            import feedparser
            if target.startswith("search:"):
                q = target[7:]
                url = f"https://medium.com/feed/tag/{quote(q.replace(' ', '-'))}"
            elif target.startswith("@"):
                url = f"https://medium.com/feed/{target}"
            elif target.startswith("tag/"):
                url = f"https://medium.com/feed/{target}"
            else:
                url = f"https://medium.com/feed/@{target.lstrip('@')}"

            feed = feedparser.parse(url)
            entries = [
                {
                    "title": e.get("title", ""),
                    "link": e.get("link", ""),
                    "summary": (e.get("summary") or "")[:2000],
                    "published": e.get("published", ""),
                    "author": e.get("author", ""),
                }
                for e in feed.entries[:20]
            ]
            return CrawlResult(
                url=url, title=feed.feed.get("title", target),
                content=json.dumps(entries, ensure_ascii=False),
                format="json", engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if entries else "partial",
                metadata={"count": len(entries)},
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name,
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
