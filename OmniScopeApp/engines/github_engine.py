"""Connecteur GitHub REST API."""
import json
import os
import time

from .base import BaseEngine, CrawlResult


class GitHubEngine(BaseEngine):
    name = "github"

    def run(self, target, params=None):
        start = time.time()
        params = params or {}
        token = os.environ.get("GITHUB_TOKEN", "")
        headers = {"Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        # target = "owner/repo" ou "search:query"
        try:
            import httpx
            if target.startswith("search:"):
                q = target[7:]
                url = f"https://api.github.com/search/repositories?q={q}&per_page=20"
            else:
                url = f"https://api.github.com/repos/{target}"
            with httpx.Client(timeout=20, headers=headers) as c:
                resp = c.get(url)
            data = resp.json()
            return CrawlResult(
                url=url, title=target, content=json.dumps(data, ensure_ascii=False),
                format="json", engine=self.name, cost_ms=self._timeit(start),
                status="success" if resp.status_code < 400 else "partial",
                metadata={"status_code": resp.status_code},
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name, cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )
