"""Connecteur arXiv Atom API."""
import time
from urllib.parse import quote

from .base import BaseEngine, CrawlResult


class ArXivEngine(BaseEngine):
    name = "arxiv"

    def run(self, target, params=None):
        start = time.time()
        params = params or {}
        query = quote(target)
        max_results = int(params.get("max_results", 20))
        url = (
            f"http://export.arxiv.org/api/query?"
            f"search_query=all:{query}&start=0&max_results={max_results}"
        )
        try:
            import httpx
            from bs4 import BeautifulSoup
            with httpx.Client(timeout=30, follow_redirects=True) as c:
                resp = c.get(url)
            soup = BeautifulSoup(resp.text, "xml")
            entries = []
            for entry in soup.find_all("entry"):
                entries.append({
                    "title": entry.title.text.strip() if entry.title else "",
                    "summary": entry.summary.text.strip() if entry.summary else "",
                    "published": entry.published.text if entry.published else "",
                    "id": entry.id.text if entry.id else "",
                })
            import json
            return CrawlResult(
                url=url, title=f"arXiv: {target}",
                content=json.dumps(entries, ensure_ascii=False),
                format="json", engine=self.name, cost_ms=self._timeit(start),
                status="success" if resp.status_code == 200 else "partial",
                metadata={"count": len(entries)},
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name, cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )
