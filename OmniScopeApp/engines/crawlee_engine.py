"""Crawlee Adaptatif (0.6+) — async-safe via asgiref, fallback httpx+BS4."""
import time

from asgiref.sync import async_to_sync

from .base import BaseEngine, CrawlResult


class CrawleeEngine(BaseEngine):
    name = "crawlee"

    def run(self, target, params=None):
        params = params or {}
        start = time.time()
        try:
            from crawlee.crawlers import PlaywrightCrawler  # noqa: F401
        except ImportError:
            return self._run_fallback(target, params, start)

        try:
            return async_to_sync(self._run_crawlee)(target, params, start)
        except Exception as e:
            return self._run_fallback(target, params, start, prior_error=str(e))

    async def _run_crawlee(self, target, params, start):
        from crawlee import ConcurrencySettings, Request
        from crawlee.crawlers import PlaywrightCrawler, PlaywrightCrawlerOptions
        from crawlee.sessions import SessionPool

        results = []

        async def request_handler(context):
            page = context.page
            html = await page.content()
            title = await page.title()
            results.append({"url": context.request.url, "html": html, "title": title})

        crawler = PlaywrightCrawler(
            options=PlaywrightCrawlerOptions(
                request_handler=request_handler,
                concurrency_settings=ConcurrencySettings(
                    max_concurrency=int(params.get("max_concurrency", 2)),
                ),
                max_requests_per_crawl=1,
                session_pool=SessionPool(max_pool_size=10),
            ),
        )
        await crawler.run([Request.from_url(target)])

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
            error="Aucune page retournée par Crawlee",
        )

    def _run_fallback(self, target, params, start, prior_error=None):
        try:
            import httpx
            from bs4 import BeautifulSoup
        except ImportError:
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
