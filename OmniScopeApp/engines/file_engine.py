"""Import fichier : PDF, CSV, XLSX, DOCX, images (OCR), texte."""
import time
from pathlib import Path

from .base import BaseEngine, CrawlResult

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tiff", ".tif",
               ".bmp", ".gif", ".webp"}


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

            # ── IMAGES : OCR ──
            if suffix in _IMAGE_EXTS:
                content, fmt = self._handle_image(path)

            # ── PDF : texte natif puis OCR si scanné ──
            elif suffix == ".pdf":
                content, fmt = self._handle_pdf(path)

            # ── Tableurs ──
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

            # ── Word ──
            elif suffix in (".docx", ".doc"):
                try:
                    from docx import Document
                    doc = Document(str(path))
                    content = "\n".join(p.text for p in doc.paragraphs)
                    fmt = "docx"
                except ImportError:
                    content = path.read_text(encoding="utf-8", errors="ignore")
                    fmt = "text"

            # ── Texte brut ──
            else:
                content = path.read_text(encoding="utf-8", errors="ignore")
                fmt = "text"

            return CrawlResult(
                url=str(path), title=path.name,
                content=content or "", format=fmt, engine=self.name,
                cost_ms=self._timeit(start), status="success",
                metadata={"path": str(path), "size_bytes": path.stat().st_size},
            )
        except Exception as e:
            return CrawlResult(
                url=str(path), engine=self.name,
                cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )

    def _handle_image(self, path):
        """OCR sur image. Fallback description si OCR indisponible."""
        from ..enrichment import ocr_if_needed
        ocr_text = ocr_if_needed(str(path))
        if ocr_text and ocr_text.strip():
            return ocr_text, "ocr"
        return f"[Image: {path.name} — OCR indisponible]", "image"

    def _handle_pdf(self, path):
        """PDF natif. Si peu de texte extrait, tente OCR."""
        content = ""
        try:
            from pdfminer.high_level import extract_text
            content = extract_text(str(path)) or ""
        except Exception:
            content = ""

        # PDF scanné (peu de texte) → OCR
        if len(content.strip()) < 100:
            from ..enrichment import ocr_if_needed
            ocr_text = ocr_if_needed(str(path))
            if ocr_text and ocr_text.strip():
                return ocr_text, "pdf_ocr"
            return content, "pdf"
        return content, "pdf"
