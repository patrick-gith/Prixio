"""Scrapy + spider-rs — isolé en subprocess pour éviter les conflits de reactor."""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .base import BaseEngine, CrawlResult


_SPIDER_SCRIPT = r'''
import scrapy
from scrapy.crawler import CrawlerProcess

TARGET = {target!r}
OUTPUT = {output!r}

class OneShot(scrapy.Spider):
    name = "omni_oneshot"
    start_urls = [TARGET]
    custom_settings = {{
        "ROBOTSTXT_OBEY": True,
        "USER_AGENT": "OmniScope/1.0 (+https://prixio.app)",
        "LOG_LEVEL": "ERROR",
        "TELNETCONSOLE_ENABLED": False,
        "FEEDS": {{
            OUTPUT: {{
                "format": "json",
                "encoding": "utf8",
                "overwrite": True,
            }}
        }},
    }}
    def parse(self, response):
        yield {{
            "url": response.url,
            "title": response.css("title::text").get() or "",
            "content": response.text,
        }}

process = CrawlerProcess(settings={{}})
process.crawl(OneShot)
process.start()
'''


class ScrapyEngine(BaseEngine):
    name = "scrapy"

    def run(self, target, params=None):
        params = params or {}
        start = time.time()
        url = target if target.startswith("http") else f"https://{target}"

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            script = tmp / "spider.py"
            output = tmp / "out.json"
            script.write_text(
                _SPIDER_SCRIPT.format(target=url, output=str(output)),
                encoding="utf-8",
            )
            try:
                proc = subprocess.run(
                    [sys.executable, str(script)],
                    capture_output=True, timeout=60, text=True,
                )
            except subprocess.TimeoutExpired:
                return CrawlResult(
                    url=url, engine=self.name,
                    cost_ms=self._timeit(start),
                    status="timeout", error="Scrapy timeout (60s)",
                )

            if proc.returncode != 0 and not output.exists():
                return self._fallback(url, start, prior_error=proc.stderr[-500:])

            if not output.exists():
                return CrawlResult(
                    url=url, engine=self.name,
                    cost_ms=self._timeit(start),
                    status="not_found", error="Aucune page retournée",
                )

            try:
                data = json.loads(output.read_text(encoding="utf-8"))
            except Exception as e:
                return self._fallback(url, start, prior_error=f"JSON invalide: {e}")

            if not data:
                return self._fallback(url, start, prior_error="Scrapy n'a rien retourné")

            r = data[0]
            return CrawlResult(
                url=r.get("url", url), title=r.get("title", ""),
                content=r.get("content", ""), format="html",
                engine=self.name, cost_ms=self._timeit(start), status="success",
            )

    def _fallback(self, url, start, prior_error=None):
        try:
            import httpx
            from bs4 import BeautifulSoup
            with httpx.Client(timeout=20, follow_redirects=True) as client:
                resp = client.get(url)
            soup = BeautifulSoup(resp.text, "html.parser")
            title = soup.title.string.strip() if soup.title and soup.title.string else ""
            return CrawlResult(
                url=url, title=title, content=resp.text, format="html",
                engine=self.name + "/fallback",
                cost_ms=self._timeit(start),
                status="success" if resp.status_code < 400 else "partial",
                metadata={"prior_error": prior_error},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name + "/fallback",
                cost_ms=self._timeit(start), status="failed",
                error=f"{e} | prior: {prior_error}",
            )
