"""Connecteur arXiv Atom API."""
import time
from urllib.parse import quote

from .base import BaseEngine, CrawlResult


class ArXivEngine(BaseEngine):
    name = "arxiv"

    def run(self, target, params=None):
        start = time.time()
        params = params or {}
        raw = (target or "").strip().strip('"\'')
        max_results = int(params.get("max_results", 20))

        # Construction des queries à essayer (fallback si timeout/0 résultats)
        queries = []
        if " " in raw:
            # 1) Phrase exacte (quoted)
            queries.append(f'"{raw}"')
            # 2) AND de mots (plus rapide, plus permissif)
            words = [w for w in raw.split() if len(w) > 2][:5]
            if words:
                queries.append(" AND ".join(f"all:{w}" for w in words))
        else:
            queries.append(raw)

        import httpx
        from bs4 import BeautifulSoup
        import json

        last_error = None
        for query in queries:
            # HTTPS direct → évite le 301 redirect qui bouffe le timeout
            url = (
                f"https://export.arxiv.org/api/query?"
                f"search_query=all:{quote(query)}&start=0&max_results={max_results}"
            )
            try:
                # Timeout 60s (le 30s était trop court pour les phrases)
                with httpx.Client(timeout=60, follow_redirects=True) as c:
                    resp = c.get(url)
                if resp.status_code >= 400:
                    last_error = f"arxiv HTTP {resp.status_code}"
                    continue
                soup = BeautifulSoup(resp.text, "xml")
                entries = []
                for entry in soup.find_all("entry"):
                    entries.append({
                        "title": entry.title.text.strip() if entry.title else "",
                        "summary": entry.summary.text.strip() if entry.summary else "",
                        "published": entry.published.text if entry.published else "",
                        "id": entry.id.text if entry.id else "",
                    })
                if entries:
                    return CrawlResult(
                        url=url, title=f"arXiv: {target}",
                        content=json.dumps(entries, ensure_ascii=False),
                        format="json", engine=self.name,
                        cost_ms=self._timeit(start), status="success",
                        metadata={"count": len(entries), "query": query},
                    )
                last_error = f"0 résultats pour {query!r}"
            except Exception as e:
                last_error = str(e)
                continue

        return CrawlResult(
            url=target, engine=self.name, cost_ms=self._timeit(start),
            status="failed", error=last_error or "arxiv: aucune query n'a abouti",
        )
