"""Fetch jobs straight from companies' career sites.

Most companies host their careers page on an applicant-tracking system (ATS) that also publishes a free,
public JSON/XML feed of open jobs: the same data the careers page shows. No login, no scraping.

To support a new ATS: write `def myats(slug) -> list[Job]` and add it to FETCHERS (and, if you can,
a URL pattern to URL_PATTERNS so it's detected from the careers link).
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone

import requests

TIMEOUT = 20
HEADERS = {"User-Agent": "job-hunt-copilot (personal job search tool)"}


class FetchError(Exception):
    pass


@dataclass
class Job:
    ext_id: str
    title: str
    location: str = ""
    url: str = ""
    posted_on: str | None = None
    department: str = ""
    description: str = ""


def _post(url: str, body: dict):
    try:
        r = requests.post(url, json=body, headers={**HEADERS, "Accept": "application/json"}, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise FetchError(f"can't reach {url.split('/')[2]}: {type(e).__name__}") from e
    if r.status_code in (404, 422):
        raise FetchError(f"{r.status_code}: Workday site not found. Check the slug (tenant.wdN/Site)")
    if r.status_code >= 400:
        raise FetchError(f"HTTP {r.status_code}")
    return r.json()


def _get(url: str, **params):
    try:
        r = requests.get(url, params=params or None, headers=HEADERS, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise FetchError(f"can't reach {url.split('/')[2]}: {type(e).__name__}") from e
    if r.status_code == 404:
        raise FetchError("404: board not found. Check the slug (the company may have changed ATS)")
    if r.status_code >= 400:
        raise FetchError(f"HTTP {r.status_code}")
    return r


def _text(raw) -> str:
    if not raw:
        return ""
    t = html.unescape(str(raw))
    t = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"[ \t]+", " ", t).strip()[:6000]


def _date(v) -> str | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):          # epoch milliseconds
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).date().isoformat()
    s = str(v)
    return s[:10] if re.match(r"\d{4}-\d{2}-\d{2}", s) else None


def _join(*parts) -> str:
    return " | ".join(dict.fromkeys(p for p in parts if p))


# ── one parser per ATS (kept apart from the HTTP call so they can be tested offline) ──
def parse_greenhouse(data: dict) -> list[Job]:
    return [Job(ext_id=str(j["id"]), title=j.get("title", ""),
                location=_join((j.get("location") or {}).get("name"), *[o.get("name") for o in j.get("offices") or []]),
                url=j.get("absolute_url", ""), posted_on=_date(j.get("first_published") or j.get("updated_at")),
                department=", ".join(d.get("name", "") for d in j.get("departments") or []),
                description=_text(j.get("content")))
            for j in data.get("jobs", [])]


def parse_lever(data: list) -> list[Job]:
    out = []
    for p in data:
        cat = p.get("categories") or {}
        remote = "Remote" if (p.get("workplaceType") or "").lower() == "remote" else ""
        out.append(Job(ext_id=str(p["id"]), title=p.get("text", ""),
                       location=_join(cat.get("location"), *(cat.get("allLocations") or []), remote),
                       url=p.get("hostedUrl", ""), posted_on=_date(p.get("createdAt")),
                       department=_join(cat.get("department"), cat.get("team")),
                       description=p.get("descriptionPlain") or _text(p.get("description"))))
    return out


def parse_ashby(data: dict) -> list[Job]:
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        out.append(Job(ext_id=str(j["id"]), title=j.get("title", ""),
                       location=_join(j.get("location"), *[s.get("location") for s in j.get("secondaryLocations") or []],
                                      "Remote" if j.get("isRemote") else ""),
                       url=j.get("jobUrl", ""), posted_on=_date(j.get("publishedAt")),
                       department=_join(j.get("department"), j.get("team")),
                       description=j.get("descriptionPlain") or _text(j.get("descriptionHtml"))))
    return out


def parse_smartrecruiters(data: dict, slug: str) -> list[Job]:
    out = []
    for p in data.get("content", []):
        loc = p.get("location") or {}
        out.append(Job(ext_id=str(p["id"]), title=p.get("name", ""),
                       location=_join(loc.get("fullLocation") or loc.get("city"), loc.get("country"),
                                      "Remote" if loc.get("remote") else ""),
                       url=f"https://jobs.smartrecruiters.com/{slug}/{p['id']}", posted_on=_date(p.get("releasedDate")),
                       department=(p.get("department") or {}).get("label", "")))
    return out


def parse_recruitee(data: dict) -> list[Job]:
    return [Job(ext_id=str(o["id"]), title=o.get("title", ""),
                location=_join(o.get("location"), o.get("city"), o.get("country"), "Remote" if o.get("remote") else ""),
                url=o.get("careers_url", ""), posted_on=_date(o.get("published_at") or o.get("created_at")),
                department=o.get("department") or "",
                description=_text(f"{o.get('description', '')} {o.get('requirements', '')}"))
            for o in data.get("offers", [])]


def parse_workable(data: dict) -> list[Job]:
    out = []
    for j in data.get("jobs", []):
        locs = [", ".join(x for x in [l.get("city"), l.get("country")] if x) for l in j.get("locations") or []]
        out.append(Job(ext_id=str(j.get("shortcode") or j.get("id")), title=j.get("title", ""),
                       location=_join(*locs, j.get("city"), j.get("country"), "Remote" if j.get("telecommuting") else ""),
                       url=j.get("url") or j.get("application_url", ""),
                       posted_on=_date(j.get("published_on") or j.get("created_at")),
                       department=j.get("department") or "", description=_text(j.get("description"))))
    return out


def parse_personio(xml_text: str, slug: str) -> list[Job]:
    root = ET.fromstring(xml_text)
    out = []
    for p in root.iter("position"):
        g = lambda tag: (p.findtext(tag) or "").strip()
        desc = " ".join(_text(d.findtext("value")) for d in p.iter("jobDescription"))
        out.append(Job(ext_id=g("id"), title=g("name"), location=_join(g("office"), *[o.text for o in p.iter("additionalOffice")]),
                       url=f"https://{slug}.jobs.personio.de/job/{g('id')}", posted_on=_date(g("createdAt")),
                       department=g("department"), description=desc))
    return out


def _workday_date(text: str, today=None) -> str | None:
    """Workday says 'Posted Today', 'Posted Yesterday', 'Posted 3 Days Ago', 'Posted 30+ Days Ago'."""
    from datetime import date, timedelta
    today = today or date.today()
    t = (text or "").lower()
    if "today" in t:
        return today.isoformat()
    if "yesterday" in t:
        return (today - timedelta(days=1)).isoformat()
    m = re.search(r"(\d+)\+?\s*day", t)
    return (today - timedelta(days=int(m.group(1)))).isoformat() if m else None


def parse_workday(data: dict, host: str, site: str, today=None) -> list[Job]:
    return [Job(ext_id=(p.get("bulletFields") or [p.get("externalPath", "")])[0] or p.get("externalPath", ""),
                title=p.get("title", ""), location=p.get("locationsText") or "",
                url=f"https://{host}/en-US/{site}{p.get('externalPath', '')}",
                posted_on=_workday_date(p.get("postedOn"), today))
            for p in data.get("jobPostings", [])]


# ── HTTP calls ──────────────────────────────────────────────────────────────
def greenhouse(slug):
    return parse_greenhouse(_get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", content="true").json())


def lever(slug):
    data = _get(f"https://api.lever.co/v0/postings/{slug}", mode="json").json()
    if not data:   # EU-hosted Lever boards answer on another domain
        data = _get(f"https://api.eu.lever.co/v0/postings/{slug}", mode="json").json()
    return parse_lever(data)


def ashby(slug):
    return parse_ashby(_get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").json())


def smartrecruiters(slug):
    data = _get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings", limit=100).json()
    return parse_smartrecruiters(data, slug)


def recruitee(slug):
    return parse_recruitee(_get(f"https://{slug}.recruitee.com/api/offers/").json())


def workable(slug):
    return parse_workable(_get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", details="true").json())


def personio(slug):
    return parse_personio(_get(f"https://{slug}.jobs.personio.de/xml").text, slug)


def workday(slug):
    """slug = 'tenant.wdN/Site', e.g. 'arm.wd1/Careers' for https://arm.wd1.myworkdayjobs.com/Careers"""
    try:
        host_part, site = slug.split("/", 1)
        tenant, wd = host_part.split(".", 1)
    except ValueError:
        raise FetchError("Workday slug must look like tenant.wdN/Site, e.g. arm.wd1/Careers")
    host = f"{tenant}.{wd}.myworkdayjobs.com"
    posts, offset = [], 0
    while True:
        data = _post(f"https://{host}/wday/cxs/{tenant}/{site}/jobs",
                     {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": ""})
        page = data.get("jobPostings") or []
        posts += page
        offset += 20
        if not page or offset >= min(int(data.get("total") or 0), 1000):
            break
    return parse_workday({"jobPostings": posts}, host, site)


FETCHERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters,
            "recruitee": recruitee, "workable": workable, "personio": personio, "workday": workday}

URL_PATTERNS = {
    "greenhouse": [r"greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)", r"boards\.eu\.greenhouse\.io/([\w-]+)"],
    "lever": [r"jobs\.(?:eu\.)?lever\.co/([\w.-]+)"],
    "ashby": [r"jobs\.ashbyhq\.com/([\w.%-]+)"],
    "smartrecruiters": [r"(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)"],
    "recruitee": [r"([\w-]+)\.recruitee\.com"],
    "workable": [r"apply\.workable\.com/([\w-]+)", r"([\w-]+)\.workable\.com"],
    "personio": [r"([\w-]+)\.jobs\.personio\.(?:de|com)"],
}
WORKDAY = re.compile(r"([\w-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)")


def detect(url: str) -> tuple[str, str] | None:
    """('greenhouse', 'acme') from a careers link like https://boards.greenhouse.io/acme, else None."""
    m = WORKDAY.search(url or "")
    if m:
        return "workday", f"{m.group(1)}.{m.group(2)}/{m.group(3)}"
    for ats, pats in URL_PATTERNS.items():
        for p in pats:
            m = re.search(p, url or "", flags=re.I)
            if m and m.group(1).lower() not in {"www", "apply", "jobs", "careers", "boards", "api"}:
                return ats, m.group(1)
    return None


def slug_guesses(name: str) -> list[str]:
    """'Acme Pay Ltd' → ['acmepayltd', 'acme-pay-ltd', 'acme']"""
    base = re.sub(r"[^a-z0-9 ]", "", (name or "").lower()).strip()
    guesses = [base.replace(" ", ""), re.sub(r"\s+", "-", base), base.split(" ")[0] if base else ""]
    return [s for s in dict.fromkeys(guesses) if s]


def probe(name: str) -> list[tuple[str, str, int]]:
    """Try the company name as a slug on every ATS. Returns [(ats, slug, n_jobs)] for the boards that answer."""
    for slug in slug_guesses(name):
        for ats, fn in FETCHERS.items():
            if ats == "workday":          # needs the exact address: paste the careers link instead
                continue
            try:
                jobs = fn(slug)
            except Exception:
                continue
            if jobs:
                return [(ats, slug, len(jobs))]
    return []


def fetch(ats: str, slug: str) -> list[Job]:
    ats = (ats or "").strip().lower()
    if ats not in FETCHERS:
        raise FetchError(f"unknown ATS '{ats}'. Supported: {', '.join(FETCHERS)}")
    if not (slug or "").strip():
        raise FetchError("no slug set")
    try:
        return FETCHERS[ats](slug.strip())
    except FetchError:
        raise
    except Exception as e:      # the feed changed shape, bad JSON, …
        raise FetchError(f"couldn't read the feed: {type(e).__name__}: {e}"[:200]) from e
