import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class CrawlResult:
    url: str = ""
    title: str = ""
    content: str = ""
    format: str = "html"
    metadata: dict = field(default_factory=dict)
    cost_ms: int = 0
    engine: str = ""
    status: str = "success"   # success | partial | blocked | timeout | not_found | failed
    error: Optional[str] = None


class BaseEngine:
    name = "base"

    def run(self, target, params=None) -> CrawlResult:
        raise NotImplementedError

    def run_with_budget(self, target, params=None, max_cost_ms=None) -> CrawlResult:
        """Exécute `run` et vérifie le budget CPU."""
        start = time.time()
        try:
            result = self.run(target, params)
        except Exception as e:
            return CrawlResult(
                url=target, engine=self.name, status="failed", error=str(e),
                cost_ms=int((time.time() - start) * 1000),
            )
        elapsed = int((time.time() - start) * 1000)
        if not result.cost_ms:
            result.cost_ms = elapsed
        if max_cost_ms and elapsed > max_cost_ms:
            result.status = "timeout"
            result.error = (result.error or "") + f" [budget {max_cost_ms}ms dépassé: {elapsed}ms]"
        return result

    def _timeit(self, start):
        return int((time.time() - start) * 1000)
