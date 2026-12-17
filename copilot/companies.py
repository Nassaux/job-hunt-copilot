"""Bulk company tools: import a list, and find job boards for companies that don't have one yet."""
from __future__ import annotations

import pandas as pd

from . import config, db, fetchers, jobs

STARTER = config.ROOT / "examples" / "european_tech_100.csv"
COLUMNS = ["name", "sector", "size", "hq", "priority", "website", "careers_url", "ats", "ats_slug", "notes"]


def import_companies(df: pd.DataFrame) -> tuple[int, int]:
    """Add companies from a table with at least a 'name' column. Existing names are skipped. Returns (added, skipped)."""
    df = df.rename(columns={c: c.strip().lower().replace(" ", "_") for c in df.columns})
    if "name" not in df:
        raise ValueError("The file needs a 'name' column")
    have = set(db.query("SELECT name FROM companies")["name"])
    added = skipped = 0
    for r in df.to_dict("records"):
        name = str(r.get("name") or "").strip()
        if not name or name in have:
            skipped += 1
            continue
        row = {k: r[k] for k in COLUMNS if k in r and pd.notna(r[k])}
        row["name"] = name
        if row.get("careers_url") and not row.get("ats"):
            hit = fetchers.detect(row["careers_url"])
            if hit:
                row["ats"], row["ats_slug"] = hit
        db.insert("companies", row)
        have.add(name)
        added += 1
    return added, skipped


def import_starter() -> tuple[int, int]:
    return import_companies(pd.read_csv(STARTER))


def find_boards(on_progress=None) -> dict:
    """For every company without a job board: use its careers link if it names one, else try its name on each ATS.
    Found boards are fetched straight away. Returns counts."""
    todo = db.query("SELECT name, careers_url FROM companies WHERE COALESCE(ats, '') = ''")
    found = 0
    for i, c in enumerate(todo.itertuples(), 1):
        if on_progress:
            on_progress(i / max(len(todo), 1), c.name)
        hit = fetchers.detect(c.careers_url or "")
        if not hit:
            res = fetchers.probe(c.name)
            hit = res[0][:2] if res else None
        if hit:
            db.execute("UPDATE companies SET ats = ?, ats_slug = ? WHERE name = ?", [hit[0], hit[1], c.name])
            jobs.refresh_company(c.name, *hit)
            found += 1
    jobs.rescore()
    return {"checked": len(todo), "found": found}
