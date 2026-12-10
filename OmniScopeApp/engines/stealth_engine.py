"""Furtivité graduée : curl_cffi → Playwright (pool) → fallback."""
import time

from .base import BaseEngine, CrawlResult
from .browser_pool import BrowserPool
from .proxy_manager import ProxyManager


class StealthEngine(BaseEngine):
    name = "stealth"

    def run(self, target, params=None):
        start = time.time()
        result = self._try_curl_cffi(target, start)
        if result.status == "success":
            return result
        result2 = self._try_playwright_stealth(target, start)
        if result2.status == "success":
            return result2
        return result2

    def _try_curl_cffi(self, target, start):
        try:
            from curl_cffi import requests as cffi_requests
        except ImportError:
            return CrawlResult(
                url=target, engine=f"{self.name}/curl_cffi",
                cost_ms=self._timeit(start), status="blocked",
                error="curl_cffi non installé",
            )
        proxy = ProxyManager().get()
        try:
            kwargs = {"impersonate": "chrome", "timeout": 25}
            if proxy:
                kwargs["proxies"] = {"http": proxy, "https": proxy}
            resp = cffi_requests.get(target, **kwargs)
            if proxy:
                (ProxyManager().mark_success(proxy) if resp.status_code < 400
                 else ProxyManager().mark_failure(proxy))
            return CrawlResult(
                url=target, content=resp.text, format="html",
                engine=f"{self.name}/curl_cffi",
                cost_ms=self._timeit(start),
                status="success" if resp.status_code < 400 else "blocked",
                metadata={"status_code": resp.status_code, "proxy": proxy},
            )
        except Exception as e:
            if proxy:
                ProxyManager().mark_failure(proxy)
            return CrawlResult(
                url=target, engine=f"{self.name}/curl_cffi",
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )

    def _try_playwright_stealth(self, target, start):
        try:
            pool = BrowserPool()
            context = pool.new_context()
        except Exception as e:
            return CrawlResult(
                url=target, engine=f"{self.name}/playwright",
                cost_ms=self._timeit(start), status="blocked",
                error=f"BrowserPool indisponible : {e}",
            )
        try:
            proxy = ProxyManager().get()
            page = context.new_page()
            if proxy:
                page.context.clear_cookies()
            page.goto(target, timeout=45000, wait_until="domcontentloaded")
            html = page.content()
            title = page.title()
            context.close()
            if proxy:
                ProxyManager().mark_success(proxy)
            return CrawlResult(
                url=target, title=title, content=html, format="html",
                engine=f"{self.name}/playwright",
                cost_ms=self._timeit(start), status="success",
                metadata={"proxy": proxy},
            )
        except Exception as e:
            try:
                context.close()
            except Exception:
                pass
            if proxy:
                ProxyManager().mark_failure(proxy)
            return CrawlResult(
                url=target, engine=f"{self.name}/playwright",
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
