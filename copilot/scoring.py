"""Is a job a match, and how good is it (1-100)? Everything is driven by the `jobs` section of the settings.

The score is a weighted average of five parts, each between 0 and 1:
    title             best phrase from jobs.scoring.title_keywords found in the title
    location          one of your places = 1, remote (if remote_ok) = 0.8, not given = 0.3, elsewhere = 0
    seniority         a "prefer" word = 1, an "avoid" word = 0, neither = 0.5
    freshness         posted ≤ 3 days ago = 1, fading to 0 at 30 days, unknown = 0.5
    company_priority  priority 1 = 1, 2 = 0.6, 3 = 0.3, not set = 0.5
then minus jobs.scoring.language_penalty if the ad asks for a language you don't list.
"""
from __future__ import annotations

import re
from datetime import date

from . import config

KNOWN_LANGUAGES = ["German", "Italian", "Portuguese", "Dutch", "Flemish", "French", "Spanish", "Polish", "Swedish",
                   "Danish", "Norwegian", "Finnish", "Czech", "Hungarian", "Romanian", "Greek", "Turkish", "Arabic",
                   "Hebrew", "Japanese", "Mandarin", "Chinese", "Korean", "Russian", "Ukrainian", "Hindi", "Catalan"]


def _has(text: str, words) -> str | None:
    t = (text or "").lower()
    for w in words or []:
        if re.search(rf"(?<![a-z]){re.escape(str(w).lower())}(?![a-z])", t):
            return w
    return None


def location_kind(location: str, cfg: dict | None = None) -> str:
    """'mine' / 'remote' / 'unknown' / 'other'"""
    cfg = cfg or config.get("jobs", {})
    if not (location or "").strip():
        return "unknown"
    if _has(location, cfg.get("locations")):
        return "mine"
    if cfg.get("remote_ok", True) and _has(location, cfg.get("remote_words")):
        return "remote"
    return "other"


def foreign_language(text: str, cfg: dict | None = None) -> str | None:
    """A language the ad requires that isn't in your list, e.g. 'German' for 'fluent German required'."""
    cfg = cfg or config.get("jobs", {})
    mine = {l.lower() for l in (cfg.get("scoring", {}).get("languages") or [])}
    others = [l for l in KNOWN_LANGUAGES if l.lower() not in mine]
    if not others:
        return None
    alt = "|".join(others)
    pats = [rf"\b({alt})[\s-]*(speaking|speaker|native|fluent|fluency|\(?c1|\(?c2|is (a )?must|required|mandatory)",
            rf"(fluent|fluency|native|proficien\w*|business[- ]level|excellent|strong)\s+(command of\s+|in\s+)?({alt})\b"]
    for p in pats:
        m = re.search(p, text or "", flags=re.I)
        if m:
            return next(g for g in m.groups() if g and g.lower() in {o.lower() for o in others}).title()
    return None


def is_match(title: str, location: str, cfg: dict | None = None) -> bool:
    cfg = cfg or config.get("jobs", {})
    if not _has(title, cfg.get("include_titles")):
        return False
    if _has(title, cfg.get("exclude_titles")):
        return False
    return location_kind(location, cfg) != "other"


def score(title: str, location: str = "", description: str = "", posted_on: str | None = None,
          company_priority=None, cfg: dict | None = None, today: date | None = None) -> tuple[int, str]:
    cfg = cfg or config.get("jobs", {})
    sc = cfg.get("scoring", {})
    w = sc.get("weights", {})
    today = today or date.today()
    parts, why = {}, []

    best, best_kw = 0.0, None
    for kw, v in (sc.get("title_keywords") or {}).items():
        if _has(title, [kw]) and float(v) > best:
            best, best_kw = float(v), kw
    parts["title"] = best
    why.append(f"title: {best_kw}" if best_kw else "title: no keyword")

    kind = location_kind(location, cfg)
    parts["location"] = {"mine": 1.0, "remote": 0.8, "unknown": 0.3, "other": 0.0}[kind]
    why.append(f"location: {kind}")

    sen = sc.get("seniority", {})
    if _has(title, sen.get("avoid")):
        parts["seniority"] = 0.0
        why.append(f"seniority: avoid ({_has(title, sen.get('avoid'))})")
    elif _has(title, sen.get("prefer")):
        parts["seniority"] = 1.0
    else:
        parts["seniority"] = 0.5

    try:
        age = (today - date.fromisoformat(str(posted_on)[:10])).days
        parts["freshness"] = max(0.0, min(1.0, 1 - (age - 3) / 27))
        why.append(f"posted {age}d ago")
    except (TypeError, ValueError):
        parts["freshness"] = 0.5

    try:
        parts["company_priority"] = {1: 1.0, 2: 0.6, 3: 0.3}.get(int(company_priority), 0.5)
    except (TypeError, ValueError):
        parts["company_priority"] = 0.5

    total_w = sum(float(w.get(k, 0)) for k in parts) or 1
    s = 100 * sum(float(w.get(k, 0)) * v for k, v in parts.items()) / total_w
    lang = foreign_language(f"{title}\n{description}", cfg)
    if lang:
        s -= float(sc.get("language_penalty", 30))
        why.append(f"asks for {lang}")
    return int(max(1, min(100, round(s)))), " · ".join(why)
