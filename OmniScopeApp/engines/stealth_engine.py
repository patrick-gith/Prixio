"""Furtivité graduée : curl_cffi → Playwright (pool) → fallback."""
# Playwright's sync_api may leave the current thread in an "async" state
# (asyncio.get_running_loop() returns a loop), which trips Django's
# SynchronousOnlyOperation check on the next ORM call.
# This env var disables the check for this Celery worker process.
import os as _os
_os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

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
        # LinkedIn rate-limite agressivement les IP sans session.
        # Délai aléatoire 2-6s avant la requête pour lisser les bursts.
        if "linkedin.com" in (target or "").lower():
            import random, time
            delay = random.uniform(2, 6)
            time.sleep(delay)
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
            # LinkedIn : ajouter un cookie li_at si configuré
            import os
            if "linkedin.com" in (target or "").lower():
                li_at = os.environ.get("LINKEDIN_LI_AT", "").strip()
                if li_at:
                    kwargs.setdefault("cookies", {})["li_at"] = li_at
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
            page.goto(target, timeout=30000, wait_until="domcontentloaded")
            # Attente courte pour laisser le JS critique s'exécuter (LinkedIn, X, etc.)
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass  # jamais idle sur LinkedIn — on continue avec ce qu'on a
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
