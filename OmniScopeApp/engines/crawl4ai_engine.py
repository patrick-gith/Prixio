"""Crawl4AI — Markdown propre pour LLM/RAG. Fallback : HTML → texte brut."""
import time

from .base import BaseEngine, CrawlResult


class Crawl4AIEngine(BaseEngine):
    name = "crawl4ai"

    def run(self, target, params=None):
        start = time.time()
        try:
            import asyncio

            from crawl4ai import AsyncWebCrawler

            async def _crawl():
                async with AsyncWebCrawler() as crawler:
                    return await crawler.arun(url=target)

            result = asyncio.run(_crawl())
            return CrawlResult(
                url=target,
                title=getattr(result, "title", "") or "",
                content=getattr(result, "markdown", getattr(result, "html", "")),
                format="markdown",
                engine=self.name,
                cost_ms=self._timeit(start),
                status="success",
            )
        except ImportError:
            return self._fallback(target, start)
        except Exception as e:
            return self._fallback(target, start, error=str(e))

    def _fallback(self, target, start, error=None):
        try:
            import httpx
            from bs4 import BeautifulSoup
            with httpx.Client(timeout=20, follow_redirects=True) as client:
                resp = client.get(target)
            soup = BeautifulSoup(resp.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
                tag.decompose()
            title = soup.title.string.strip() if soup.title and soup.title.string else ""
            text = soup.get_text(separator="\n", strip=True)
            return CrawlResult(
                url=target, title=title,
                content=text, format="markdown",
                engine=self.name + "/fallback",
                cost_ms=self._timeit(start),
                status="success" if not error else "partial",
                error=error,
            )
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name + "/fallback",
                cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )