"""Connecteur applications embarquées (Home Assistant REST API générique)."""
import json
import os
import time

from .base import BaseEngine, CrawlResult


class EmbeddedEngine(BaseEngine):
    name = "embedded"

    def run(self, target, params=None):
        start = time.time()
        base = os.environ.get("HA_URL", "")
        token = os.environ.get("HA_TOKEN", "")
        if not base or not token:
            return CrawlResult(
                url=target, engine=self.name,
                cost_ms=self._timeit(start), status="failed",
                error="HA_URL / HA_TOKEN non configurés. "
                      "Définissez-les pour activer les apps embarquées.",
            )
        endpoint = target.lstrip("/")
        url = f"{base.rstrip('/')}/api/{endpoint}"
        try:
            import httpx
            with httpx.Client(timeout=15, headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }) as c:
                r = c.get(url)
            # Convertit tout en JSON lisible
            try:
                payload = json.dumps(r.json(), ensure_ascii=False)
            except Exception:
                payload = r.text
            return CrawlResult(
                url=url, title=target,
                content=payload, format="json",
                engine=self.name,
                cost_ms=self._timeit(start),
                status="success" if r.status_code < 400 else "partial",
                metadata={"status_code": r.status_code, "endpoint": endpoint},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name,
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
