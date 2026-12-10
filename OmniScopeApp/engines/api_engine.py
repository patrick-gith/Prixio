import json
import time

from .base import BaseEngine, CrawlResult


class APIEngine(BaseEngine):
    name = "api"

    def run(self, target, params=None):
        start = time.time()
        params = params or {}
        try:
            import httpx
            headers = params.get("headers", {})
            with httpx.Client(timeout=25, follow_redirects=True) as client:
                resp = client.request(
                    params.get("method", "GET"), target,
                    headers=headers, json=params.get("body"),
                )
            try:
                content = json.dumps(resp.json(), ensure_ascii=False)
                fmt = "json"
            except Exception:
                content = resp.text
                fmt = "text"
            return CrawlResult(
                url=target, content=content, format=fmt,
                engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if resp.status_code < 400 else "partial",
                metadata={"status_code": resp.status_code},
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name,
                cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )