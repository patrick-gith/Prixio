"""Extraction structurée JobPosting (multi-strategy).

Flow :
1. JSON-LD JobPosting (Indeed, Welcome to the Jungle, Glassdoor, Monster)
2. LinkedIn Guest API JSON (public endpoint, données complètes)
3. LinkedIn Guest API HTML (fallback si JSON absent)
4. LinkedIn DOM extraction (sélecteurs 2024-2025)
5. OpenGraph LinkedIn-specific parsing (regex sur og:title + og:description)
6. OpenGraph generic (autres sites)
"""
import json
import logging
import re

logger = logging.getLogger(__name__)


def extract_job_posting_from_metadata(md, url=None):
    md = md or {}

    # 1. JSON-LD JobPosting
    job = _from_json_ld(md)
    if job:
        job["_source"] = "json_ld"
        return job

    # 2-4. LinkedIn-specific
    if url and _is_linkedin_job_url(url):
        job = _from_linkedin_guest_api(url)
        if job:
            job["_source"] = "linkedin_api"
            return job
        job = _from_linkedin_dom(md)
        if job:
            job["_source"] = "linkedin_dom"
            return job
        job = _from_linkedin_og(md)
        if job:
            job["_source"] = "linkedin_og"
            return job

    # 5-6. OpenGraph générique
    job = _from_open_graph(md)
    if job:
        job["_source"] = "open_graph"
        return job

    return None


def extract_job_posting(rec):
    return extract_job_posting_from_metadata(
        getattr(rec, "metadata", None) or {},
        url=getattr(rec, "url", None),
    )


# ═══════════════════════════════════════════════════════════════════
#  1. JSON-LD JobPosting
# ═══════════════════════════════════════════════════════════════════

def _from_json_ld(md):
    for blob in md.get("json_ld") or []:
        if not isinstance(blob, dict):
            continue
        if "@graph" in blob and isinstance(blob["@graph"], list):
            for item in blob["@graph"]:
                if _is_job_posting(item):
                    return _parse_job_posting(item)
        if _is_job_posting(blob):
            return _parse_job_posting(blob)
    return None


def _is_job_posting(blob):
    if not isinstance(blob, dict):
        return False
    t = blob.get("@type")
    return "JobPosting" in t if isinstance(t, list) else t == "JobPosting"


def _parse_job_posting(blob):
    result = {
        "job_title": blob.get("title"),
        "description": _clean_html(blob.get("description")),
        "date_posted": blob.get("datePosted"),
        "valid_through": blob.get("validThrough"),
        "employment_type": _normalize_employment_type(blob.get("employmentType")),
        "experience_requirements": _stringify(blob.get("experienceRequirements")),
        "education_requirements": _stringify(blob.get("educationRequirements")),
        "skills": _stringify_list(blob.get("skills")),
        "benefits": _stringify_list(blob.get("jobBenefits") or blob.get("benefits")),
        "industry": blob.get("industry"),
        "occupational_category": blob.get("occupationalCategory"),
    }
    org = blob.get("hiringOrganization")
    if isinstance(org, dict):
        result["company"] = {
            "name": org.get("name"),
            "same_as": org.get("sameAs"),
            "logo": _get_url(org.get("logo")),
        }
    locs = blob.get("jobLocation")
    if not isinstance(locs, list):
        locs = [locs] if locs else []
    locations = []
    for loc in locs:
        if not isinstance(loc, dict):
            continue
        addr = loc.get("address") or {}
        entry = {
            "locality": addr.get("addressLocality"),
            "region": addr.get("addressRegion"),
            "country": addr.get("addressCountry"),
            "postal_code": addr.get("postalCode"),
        }
        if "TELECOMMUTE" in str(loc.get("@type") or "").upper():
            entry["remote"] = True
        locations.append({k: v for k, v in entry.items() if v})
    if locations:
        result["locations"] = locations
    sal = blob.get("baseSalary")
    if isinstance(sal, dict):
        val = sal.get("value")
        salary = {"currency": sal.get("currency")}
        if isinstance(val, dict):
            salary.update(min=val.get("minValue"), max=val.get("maxValue"),
                          value=val.get("value"), unit=val.get("unitText"))
        elif val is not None:
            salary.update(value=val, unit=sal.get("unitText"))
        result["salary"] = {k: v for k, v in salary.items() if v is not None}
    return {k: v for k, v in result.items() if v not in (None, "", [], {})}


# ═══════════════════════════════════════════════════════════════════
#  2. LinkedIn Guest API (JSON ou HTML)
# ═══════════════════════════════════════════════════════════════════

def _is_linkedin_job_url(url):
    return "linkedin.com/jobs/view/" in (url or "").lower()


def _linkedin_job_id(url):
    m = re.search(r'/jobs/view/(?:[^/]+-)?(\d+)', url or '')
    return m.group(1) if m else None


def _from_linkedin_guest_api(url):
    job_id = _linkedin_job_id(url)
    if not job_id:
        return None
    try:
        from curl_cffi import requests as cffi
    except ImportError:
        return None

    api_url = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
    headers = {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"https://www.linkedin.com/jobs/view/{job_id}/",
    }
    try:
        resp = cffi.get(api_url, impersonate="chrome", timeout=20, headers=headers)
        if resp.status_code != 200:
            logger.info("LinkedIn guest API HTTP %d for %s", resp.status_code, job_id)
            return None

        # Try JSON first
        try:
            data = resp.json()
            info = data.get("jobPostingInfo") or data
            if isinstance(info, dict) and info.get("title"):
                return _parse_linkedin_json(info)
        except Exception:
            pass

        # Fallback: HTML response → parse
        if "<" in resp.text[:200]:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(resp.text, "html.parser")
            title_el = soup.select_one("h2.topcard__title, h1.top-card-layout__title")
            co_el = soup.select_one(".topcard__org-name-link, .topcard__flavor")
            loc_el = soup.select_one(".topcard__flavor--bullet")
            desc_el = soup.select_one(".description__text, .show-more-less-html__markup")
            result = {}
            if title_el:
                result["job_title"] = title_el.get_text(strip=True)
            if co_el:
                result["company"] = {"name": co_el.get_text(strip=True)}
            if loc_el:
                result["locations"] = [{"locality": loc_el.get_text(strip=True)}]
            if desc_el:
                result["description"] = desc_el.get_text("\n", strip=True)[:5000]
            if result.get("job_title"):
                return result
        return None
    except Exception as e:
        logger.debug("LinkedIn guest API failed: %s", e)
        return None


def _parse_linkedin_json(info):
    result = {
        "job_title": info.get("title"),
        "description": _clean_html(info.get("description")),
        "company": {"name": info.get("companyName")},
        "date_posted": info.get("listedAt"),
        "employment_type": info.get("employmentType"),
        "seniority_level": info.get("seniorityLevel"),
        "workplace_types": info.get("workplaceTypes"),
    }
    loc = info.get("location")
    if loc:
        result["locations"] = [{"locality": loc, "raw": loc}]
    for key_in, key_out in [
        ("jobFunctions", "job_function"),
        ("industries", "industry"),
    ]:
        v = info.get(key_in)
        if isinstance(v, list) and v:
            result[key_out] = v[0] if len(v) == 1 else ", ".join(str(x) for x in v[:5])
        elif isinstance(v, str) and v:
            result[key_out] = v
    sal = info.get("salaryInsights") or {}
    if isinstance(sal, dict) and sal:
        result["salary"] = {
            k: v for k, v in {
                "min": sal.get("minSalary"),
                "max": sal.get("maxSalary"),
                "currency": sal.get("currencyCode"),
                "unit": sal.get("payPeriod"),
            }.items() if v is not None
        }
    return {k: v for k, v in result.items() if v not in (None, "", [], {})}


# ═══════════════════════════════════════════════════════════════════
#  3. LinkedIn DOM (HTML page capturée par stealth)
# ═══════════════════════════════════════════════════════════════════

def _from_linkedin_dom(md):
    content = md.get("_raw_html") or ""
    if not content:
        return None
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return None
    soup = BeautifulSoup(content, "html.parser")
    result = {}

    for sel in ("h1.top-card-layout__title", "h1.topcard__title",
                "h1.jobs-unified-top-card__job-title",
                "h1[data-test-id='job-title']"):
        el = soup.select_one(sel)
        if el:
            result["job_title"] = el.get_text(strip=True)
            break

    for sel in (".topcard__org-name-link", ".jobs-unified-top-card__company-name",
                ".topcard__flavor"):
        el = soup.select_one(sel)
        if el:
            name = el.get_text(strip=True)
            # LinkedIn concatène parfois "Société | Sous-titre" — garde juste le 1er
            if " | " in name:
                name = name.split(" | ")[0].strip()
            result["company"] = {"name": name}
            break

    for sel in (".topcard__flavor--bullet", ".jobs-unified-top-card__bullet"):
        el = soup.select_one(sel)
        if el:
            result["locations"] = [{"locality": el.get_text(strip=True)}]
            break

    for sel in (".show-more-less-html__markup", ".description__text",
                ".jobs-description-content__text", "section.description"):
        el = soup.select_one(sel)
        if el:
            result["description"] = el.get_text("\n", strip=True)[:5000]
            break

    return result if result.get("job_title") else None


# ═══════════════════════════════════════════════════════════════════
#  4. LinkedIn OpenGraph (fallback robuste — c'est ce qu'on a)
# ═══════════════════════════════════════════════════════════════════

def _from_linkedin_og(md):
    og = md.get("open_graph") or {}
    title = (og.get("og:title") or "").strip()
    desc = (og.get("og:description") or "").strip()
    og_url = og.get("og:url") or ""
    image = og.get("og:image") or ""

    if not title and not desc:
        return None

    result = {}

    # og:title format LinkedIn :
    #   "{job_title} at {company} — {location} | LinkedIn Jobs"
    #   ou "{job_title} at {company} | LinkedIn Jobs"  (sans location)
    core = title
    for suffix in (" | LinkedIn Jobs", " | LinkedIn", " - LinkedIn"):
        if core.endswith(suffix):
            core = core[:-len(suffix)]
            break

    job_part, loc_part = core, None
    if " — " in core:
        job_part, loc_part = core.rsplit(" — ", 1)
    elif " - " in core and " at " in core:
        # parfois "Title at Company - Location"
        head, tail = core.rsplit(" - ", 1)
        if " at " in head:
            job_part, loc_part = head, tail

    if " at " in job_part:
        jt, co = job_part.split(" at ", 1)
        result["job_title"] = jt.strip()
        result["company"] = {"name": co.strip()}
    else:
        result["job_title"] = job_part.strip()

    if loc_part:
        result["locations"] = [{"locality": loc_part.strip()}]

    # og:description LinkedIn :
    #   "Apply for {title} at {company} in {location}. {employment_type} {seniority} role. See responsibilities, ..."
    #   ou "Apply for {title} at {company} in {location}."
    if desc:
        m = re.match(r'Apply for (.+?) at (.+?) in ([^.]+)\.\s*(.+)', desc)
        if m:
            result.setdefault("job_title", m.group(1).strip())
            result.setdefault("company", {"name": m.group(2).strip()})
            if "locations" not in result:
                result["locations"] = [{"locality": m.group(3).strip()}]
            rest = m.group(4)
            # "Full-time Associate role. See responsibilities..."
            m2 = re.match(r'([A-Za-z-]+)\s+(.+?)\s+role\b', rest)
            if m2:
                result["employment_type"] = m2.group(1)
                seniority = m2.group(2).strip()
                if seniority and seniority.lower() != "role":
                    result["seniority_level"] = seniority
        result["description"] = desc[:3000]

    if image:
        result.setdefault("company", {}).setdefault("logo", image)
    if og_url:
        result["canonical_url"] = og_url

    return {k: v for k, v in result.items() if v not in (None, "", [], {})}


# ═══════════════════════════════════════════════════════════════════
#  5. OpenGraph generic (autres sites)
# ═══════════════════════════════════════════════════════════════════

def _from_open_graph(md):
    og = md.get("open_graph") or {}
    title = og.get("og:title") or ""
    desc = og.get("og:description") or ""
    og_url = og.get("og:url") or ""
    if not title and not desc:
        return None

    result = {}
    site_markers = {
        "linkedin", "linkedin jobs", "indeed", "glassdoor",
        "welcome to the jungle", "welcometothejungle", "monster",
        "careerbuilder", "stack overflow jobs",
    }
    parts = [p.strip() for p in re.split(r'\s*[|—–]\s*', title) if p.strip()]
    parts = [p for p in parts if p.lower() not in site_markers]
    if parts:
        result["job_title"] = parts[0]
    if len(parts) >= 2:
        result["company"] = {"name": parts[1]}
    if len(parts) >= 3:
        result["locations"] = [{"locality": parts[2]}]
    if desc:
        result["description"] = desc[:3000]
    if og_url:
        result["canonical_url"] = og_url
    return result if result.get("job_title") else None


# ═══════════════════════════════════════════════════════════════════
#  UTILITIES
# ═══════════════════════════════════════════════════════════════════

_EMPLOYMENT_TYPE_MAP = {
    "FULL_TIME": "Full-time", "PART_TIME": "Part-time",
    "CONTRACTOR": "Contract", "TEMPORARY": "Temporary",
    "INTERN": "Internship", "VOLUNTEER": "Volunteer",
    "PER_DIEM": "Per diem", "OTHER": "Other",
}


def _clean_html(html):
    if not html:
        return ""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        return soup.get_text(separator="\n", strip=True)
    except Exception:
        return html


def _normalize_employment_type(et):
    if not et:
        return None
    if isinstance(et, list):
        et = et[0] if et else None
    return _EMPLOYMENT_TYPE_MAP.get(str(et).upper(), str(et))


def _stringify(value):
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    if isinstance(value, dict):
        return value.get("name") or str(value)
    return str(value)


def _stringify_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(v) for v in value if v]
    return [str(value)]


def _get_url(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return value.get("url") or value.get("@id")
    return None
