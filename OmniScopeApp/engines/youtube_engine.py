"""Connecteur YouTube Data API v3 (fallback : RSS chaîne)."""
import json
import os
import time
from urllib.parse import quote

from .base import BaseEngine, CrawlResult


class YouTubeEngine(BaseEngine):
    name = "youtube"

    def run(self, target, params=None):
        start = time.time()
        api_key = os.environ.get("YOUTUBE_API_KEY", "")
        if api_key:
            return self._api_search(target, api_key, start)
        return self._rss_fallback(target, start)

    def _api_search(self, query, api_key, start):
        try:
            import httpx
            url = "https://www.googleapis.com/youtube/v3/search"
            with httpx.Client(timeout=20) as c:
                r = c.get(url, params={
                    "part": "snippet", "q": query, "type": "video",
                    "maxResults": 20, "key": api_key,
                })
            data = r.json()
            items = data.get("items", [])
            payload = []
            for it in items:
                s = it.get("snippet", {})
                vid = it.get("id", {}).get("videoId", "")
                payload.append({
                    "video_id": vid,
                    "title": s.get("title", ""),
                    "description": s.get("description", "")[:500],
                    "channel": s.get("channelTitle", ""),
                    "published": s.get("publishedAt", ""),
                    "url": f"https://youtube.com/watch?v={vid}",
                })
            return CrawlResult(
                url="youtube://search", title=f"YouTube: {query}",
                content=json.dumps(payload, ensure_ascii=False),
                format="json", engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if items else "partial",
                metadata={"count": len(items)},
            )
        except Exception as e:
            return CrawlResult(
                url=query, engine=self.name,
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )

    def _rss_fallback(self, target, start):
        """Si target ressemble à un channel_id, lire son RSS."""
        try:
            import feedparser
            if target.startswith("UC"):
                url = f"https://www.youtube.com/feeds/videos.xml?channel_id={target}"
            else:
                # Recherche via Invidious (fallback gratuit)
                url = f"https://yewtu.be/feed/search?q={quote(target)}&type=video"
            feed = feedparser.parse(url)
            entries = [
                {
                    "title": e.get("title", ""),
                    "link": e.get("link", ""),
                    "published": e.get("published", ""),
                }
                for e in feed.entries[:20]
            ]
            return CrawlResult(
                url=url, title=f"YouTube: {target}",
                content=json.dumps(entries, ensure_ascii=False),
                format="json", engine=self.name + "/rss",
                cost_ms=self._timeit(start),
                status="success" if entries else "partial",
                metadata={"count": len(entries)},
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name + "/rss",
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
