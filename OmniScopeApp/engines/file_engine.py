import time
from pathlib import Path

from .base import BaseEngine, CrawlResult


class FileEngine(BaseEngine):
    name = "file"

    def run(self, target, params=None):
        start = time.time()
        path = Path(target)
        if not path.exists():
            return CrawlResult(
                url=str(path), engine=self.name,
                cost_ms=self._timeit(start),
                status="not_found", error="Fichier introuvable",
            )
        try:
            suffix = path.suffix.lower()
            if suffix == ".pdf":
                from pdfminer.high_level import extract_text
                content = extract_text(str(path))
                fmt = "pdf"
            elif suffix in (".csv", ".tsv"):
                content = path.read_text(encoding="utf-8", errors="ignore")
                fmt = "csv"
            elif suffix in (".xlsx", ".xlsm"):
                from openpyxl import load_workbook
                wb = load_workbook(str(path), read_only=True, data_only=True)
                rows = []
                for sheet in wb.worksheets:
                    for row in sheet.iter_rows(values_only=True):
                        rows.append(row)
                content = str(rows)
                fmt = "xlsx"
            else:
                content = path.read_text(encoding="utf-8", errors="ignore")
                fmt = "text"
            return CrawlResult(
                url=str(path), title=path.name,
                content=content, format=fmt, engine=self.name,
                cost_ms=self._timeit(start), status="success",
            )
        except Exception as e:
            return CrawlResult(
                url=str(path), engine=self.name,
                cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )