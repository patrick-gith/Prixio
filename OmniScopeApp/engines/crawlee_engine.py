"""Crawlee Adaptatif — utilise asyncio.run (pas async_to_sync) pour Playwright."""
import asyncio
import logging
import time

from .base import BaseEngine, CrawlResult

logger = logging.getLogger(__name__)


class CrawleeEngine(BaseEngine):
    name = "crawlee"

    def run(self, target, params=None):
        params = params or {}
        start = time.time()

        try:
            from crawlee.crawlers import PlaywrightCrawler  # noqa: F401
        except Exception as e:
            logger.warning("Crawlee import failed: %s", e)
            return self._run_fallback(target, params, start, prior_error=f"import: {e}")

        # asyncio.run() crée un event loop frais — bien plus compatible avec
        # Playwright que asgiref.async_to_sync (qui spawn des threads et casse
        # la gestion des sous-processus Chromium).
        try:
            return asyncio.run(self._run_crawlee(target, params, start))
        except Exception as e:
            import traceback
            error_msg = f"{type(e).__name__}: {str(e)[:300]}"
            logger.error(
                "Crawlee run failed: %s\n%s", error_msg, traceback.format_exc(),
            )
            return self._run_fallback(target, params, start, prior_error=error_msg)

    async def _run_crawlee(self, target, params, start):
        from crawlee.crawlers import PlaywrightCrawler

        results = []

        # API Crawlee 0.6 : pas de PlaywrightCrawlerOptions, on utilise un router
        crawler = PlaywrightCrawler(
            max_requests_per_crawl=1,
            headless=True,
            # ─── IMPORTANT : Chromium en Docker a besoin de --no-sandbox ───
            browser_launch_options={
                "args": [
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--disable-blink-features=AutomationControlled",
                ],
            },
        )

        @crawler.router.default_handler
        async def request_handler(context):
            try:
                page = context.page
                html = await page.content()
                title = await page.title()
                results.append({
                    "url": context.request.url,
                    "html": html,
                    "title": title,
                })
            except Exception as e:
                logger.warning("request_handler error: %s", e)

        await crawler.run([target])

        if results:
            r = results[0]
            return CrawlResult(
                url=r["url"], title=r["title"],
                content=r["html"], format="html",
                engine=self.name, cost_ms=self._timeit(start), status="success",
            )
        return CrawlResult(
            url=target, engine=self.name,
            cost_ms=self._timeit(start), status="failed",
            error="Aucune page retournée par Crawlee (request_handler vide)",
        )

    def _run_fallback(self, target, params, start, prior_error=None):
        try:
            import httpx
            from bs4 import BeautifulSoup
        except Exception:
            return CrawlResult(
                url=target, engine=self.name, cost_ms=self._timeit(start),
                status="failed",
                error=f"httpx/bs4 non installés. {prior_error or ''}",
            )
        try:
            with httpx.Client(timeout=20, follow_redirects=True) as client:
                resp = client.get(target, headers={
                    "User-Agent": "Mozilla/5.0 (compatible; OmniScope/1.0)",
                    "Accept-Language": "fr,en;q=0.8",
                })
            soup = BeautifulSoup(resp.text, "html.parser")
            title = soup.title.string.strip() if soup.title and soup.title.string else ""
            return CrawlResult(
                url=target, title=title, content=resp.text, format="html",
                engine=self.name + "/fallback",
                cost_ms=self._timeit(start),
                status="success" if resp.status_code < 400 else "partial",
                metadata={"status_code": resp.status_code,
                          "prior_error": prior_error},
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name + "/fallback",
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
