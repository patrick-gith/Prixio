"""Enrichissement HTML → métadonnées structurées, tableaux, images, OCR, date."""
import json
import logging
import re

logger = logging.getLogger(__name__)


def enrich_record(rec):
    """Enrichit SourceRecord.metadata avec tableaux, JSON-LD, OG, images, date."""
    if not rec.raw_content:
        return
    fmt = (rec.format or "").lower()
    if fmt not in ("html", "markdown", "text"):
        return

    md = dict(rec.metadata or {})
    html = rec.raw_content

    if fmt == "html":
        md.update(extract_tables(html))
        md.update(extract_structured_metadata(html))
        md.update(extract_images(html))
        # Multi-strategy job posting (LinkedIn API → DOM → OG)
        try:
            from .job_extractor import extract_job_posting_from_metadata
            md["_raw_html"] = html
            job = extract_job_posting_from_metadata(md, url=rec.url)
            md.pop("_raw_html", None)
            if job:
                md["job_posting"] = job
                logger.info("job_posting via %s: %s @ %s",
                            job.get("_source"), job.get("job_title"),
                            (job.get("company") or {}).get("name"))
        except Exception as e:
            logger.warning("job_extractor failed: %s", e)
    else:
        md["tables"] = []
        md["images"] = []
        md["content_date"] = None

    rec.metadata = md
    rec.save(update_fields=["metadata"])


def extract_tables(html):
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return {"tables": []}
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for t in soup.find_all("table")[:20]:
        rows = []
        for tr in t.find_all("tr")[:50]:
            cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            if cells:
                rows.append(cells)
        if rows:
            headers = rows[0]
            data = rows[1:] if len(rows) > 1 else []
            out.append({"headers": headers, "rows": data, "n_rows": len(data)})
    return {"tables": out}


def extract_structured_metadata(html):
    """Extrait JSON-LD, OpenGraph, meta standards ET date de contenu."""
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return {}
    soup = BeautifulSoup(html, "html.parser")

    meta = {}
    for tag in soup.find_all("meta"):
        key = tag.get("property") or tag.get("name")
        val = tag.get("content")
        if key and val:
            meta[key] = val

    json_ld = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            json_ld.append(json.loads(script.string or ""))
        except Exception:
            pass

    og = {k: v for k, v in meta.items() if k.startswith("og:")}

    # ── Extraction de la date de contenu (JSON-LD + OG + meta) ──
    content_date = None
    for blob in json_ld:
        if isinstance(blob, dict):
            for key in ("datePublished", "dateModified", "dateCreated"):
                if blob.get(key):
                    content_date = blob[key]
                    break
        if content_date:
            break
    if not content_date:
        for key in ("article:published_time", "og:published_time",
                    "og:updated_time", "article:modified_time"):
            if meta.get(key):
                content_date = meta[key]
                break

    return {
        "open_graph": og,
        "json_ld": json_ld[:5],
        "meta_count": len(meta),
        "content_date": content_date,
    }


def extract_images(html):
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return {"images": []}
    soup = BeautifulSoup(html, "html.parser")
    imgs = []
    for tag in soup.find_all("img")[:30]:
        src = tag.get("src") or tag.get("data-src")
        if not src:
            continue
        imgs.append({
            "src": src[:500],
            "alt": (tag.get("alt") or "")[:300],
            "title": (tag.get("title") or "")[:300],
            "width": tag.get("width"),
            "height": tag.get("height"),
        })
    return {"images": imgs}


def ocr_if_needed(file_path):
    """OCR gracieux : retourne '' si tesseract absent, sinon texte extrait."""
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        return ""
    try:
        with Image.open(file_path) as img:
            return pytesseract.image_to_string(img, lang="fra+eng")[:5000]
    except Exception as e:
        logger.info("OCR skipped (%s): %s", file_path, e)
        return ""
