"""Connecteurs Google Play + App Store."""
import json
import time

from .base import BaseEngine, CrawlResult


class MobileAppEngine(BaseEngine):
    name = "mobile_app"

    def run(self, target, params=None):
        params = params or {}
        start = time.time()
        store = params.get("store", "play")
        app_id = target.split(":", 1)[1] if ":" in target else target

        try:
            if store == "play":
                return self._google_play(app_id, start)
            elif store == "appstore":
                return self._app_store(app_id, start)
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name, cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )
        return CrawlResult(
            url=target, engine=self.name, cost_ms=self._timeit(start),
            status="failed", error=f"Store inconnu: {store}",
        )

    def _google_play(self, app_id, start):
        import httpx
        from bs4 import BeautifulSoup
        url = f"https://play.google.com/store/apps/details?id={app_id}&hl=fr"
        with httpx.Client(timeout=20, follow_redirects=True) as c:
            resp = c.get(url, headers={"Accept-Language": "fr-FR,fr;q=0.9"})
        soup = BeautifulSoup(resp.text, "html.parser")
        title = soup.title.string.strip() if soup.title and soup.title.string else app_id
        return CrawlResult(
            url=url, title=title, content=resp.text, format="html",
            engine=self.name, cost_ms=self._timeit(start),
            status="success" if resp.status_code == 200 else "not_found",
            metadata={"store": "play", "app_id": app_id},
        )

    def _app_store(self, app_id, start):
        import httpx
        url = f"https://itunes.apple.com/lookup?id={app_id}"
        with httpx.Client(timeout=20) as c:
            resp = c.get(url)
        data = resp.json()
        results = data.get("results") or []
        if not results:
            return CrawlResult(
                url=url, engine=self.name, cost_ms=self._timeit(start),
                status="not_found", error="App introuvable",
            )
        app = results[0]
        return CrawlResult(
            url=url, title=app.get("trackName", app_id),
            content=json.dumps(app, ensure_ascii=False),
            format="json", engine=self.name,
            cost_ms=self._timeit(start), status="success",
            metadata={"store": "appstore", "app_id": app_id},
        )
