"""Connecteur LinkedIn — scraping public via /in/ et /company/."""
import json
import re
import time
from urllib.parse import quote

from .base import BaseEngine, CrawlResult
from .proxy_manager import ProxyManager


class LinkedInEngine(BaseEngine):
    name = "linkedin"

    def run(self, target, params=None):
        start = time.time()
        # target = "in/username" ou "company/name" ou "search:query"
        try:
            import httpx
            from bs4 import BeautifulSoup

            if target.startswith("search:"):
                q = target[7:]
                url = f"https://www.linkedin.com/pub/dir?firstName=&lastName={quote(q)}"
            elif target.startswith(("in/", "company/")):
                url = f"https://www.linkedin.com/{target}"
            else:
                url = f"https://www.linkedin.com/{target}"

            headers = {
                "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) "
                              "Chrome/131.0.0.0 Safari/537.36"),
                "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
            }
            proxy = ProxyManager().get()
            if proxy:
                headers["X-Forwarded-For"] = ""

            with httpx.Client(timeout=25, headers=headers, follow_redirects=True) as c:
                r = c.get(url)
            if r.status_code == 999:
                return CrawlResult(
                    url=url, engine=self.name,
                    cost_ms=self._timeit(start), status="blocked",
                    error="LinkedIn anti-bot (status 999)",
                )
            soup = BeautifulSoup(r.text, "html.parser")
            title = soup.title.string.strip() if soup.title and soup.title.string else target
            meta = {}
            for tag in soup.find_all("meta"):
                key = tag.get("property") or tag.get("name")
                val = tag.get("content")
                if key and val:
                    meta[key] = val
            return CrawlResult(
                url=url, title=title, content=r.text, format="html",
                engine=self.name, cost_ms=self._timeit(start),
                status="success" if r.status_code < 400 else "partial",
                metadata={"status_code": r.status_code, "og": {
                    k: v for k, v in meta.items() if k.startswith("og:")
                }},
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name,
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
