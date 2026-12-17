"""Find things out about a company: a short description from its website, and handy search links.

LinkedIn isn't scraped (its terms forbid it); instead you get one-click searches that open in your browser.
"""
from __future__ import annotations

import html
import re
from urllib.parse import quote_plus

import requests


def description(website: str) -> str | None:
    """The site's own one-line description (meta description / og:description), if it has one."""
    if not website:
        return None
    url = website if website.startswith("http") else f"https://{website}"
    try:
        page = requests.get(url, timeout=12, headers={"User-Agent": "Mozilla/5.0 (job-hunt-copilot)"}).text[:300_000]
    except requests.RequestException:
        return None
    for pat in [r'<meta[^>]+(?:name|property)=["\'](?:og:)?description["\'][^>]+content=["\']([^"\']+)',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:name|property)=["\'](?:og:)?description']:
        m = re.search(pat, page, flags=re.I)
        if m:
            return html.unescape(m.group(1)).strip()[:500]
    return None


def links(company: str, website: str | None = None, roles: str = "recruiter OR talent acquisition") -> dict[str, str]:
    q = quote_plus
    dom = re.sub(r"^https?://(www\.)?", "", website or "").split("/")[0]
    return {
        "LinkedIn page": f"https://www.linkedin.com/search/results/companies/?keywords={q(company)}",
        "People at the company (LinkedIn)": f"https://www.linkedin.com/search/results/people/?keywords={q(company + ' ' + roles)}",
        "Same search via Google": f"https://www.google.com/search?q={q(f'site:linkedin.com/in \"{company}\" ({roles})')}",
        "Jobs on LinkedIn": f"https://www.linkedin.com/jobs/search/?keywords={q(company)}",
        "Glassdoor reviews": f"https://www.glassdoor.com/Search/results.htm?keyword={q(company)}",
        "News": f"https://news.google.com/search?q={q(company)}",
        **({"Careers page (Google)": f"https://www.google.com/search?q={q(f'site:{dom} careers OR jobs')}"} if dom else {}),
    }
