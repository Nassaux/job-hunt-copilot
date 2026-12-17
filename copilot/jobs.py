"""Refresh jobs from career sites, keep track of what closed, and (re)score everything."""
from __future__ import annotations

from datetime import date

from . import config, db, fetchers, scoring


def rescore() -> int:
    """Recompute match + score for every stored job (run after changing the jobs settings)."""
    cfg = config.get("jobs", {})
    prio = dict(db.query("SELECT name, priority FROM companies").values.tolist())
    jobs = db.query("SELECT id, company, title, location, description, posted_on FROM jobs")
    with db.connect() as con:
        for r in jobs.itertuples():
            s, why = scoring.score(r.title, r.location, r.description, r.posted_on, prio.get(r.company), cfg)
            con.execute("UPDATE jobs SET score = ?, score_reasons = ?, in_scope = ? WHERE id = ?",
                        [s, why, int(scoring.is_match(r.title, r.location, cfg)), r.id])
    return len(jobs)


def refresh_company(name: str, ats: str, slug: str) -> dict:
    """Fetch one company's board. Never raises: problems are stored on the company row so the UI can flag them."""
    today = date.today().isoformat()
    try:
        found = fetchers.fetch(ats, slug)
    except fetchers.FetchError as e:
        db.execute("UPDATE companies SET fetch_status = 'broken', fetch_error = ?, last_fetched = ? WHERE name = ?",
                   [str(e), today, name])
        return {"company": name, "status": "broken", "error": str(e), "new": 0, "closed": 0, "open": 0}

    existing = db.query("SELECT id, ext_id, closed_on FROM jobs WHERE company = ?", [name])
    have = dict(zip(existing["ext_id"], existing["id"]))
    seen, new = set(), 0
    with db.connect() as con:
        for j in found:
            seen.add(j.ext_id)
            if j.ext_id in have:
                con.execute("UPDATE jobs SET title=?, location=?, url=?, department=?, description=?, last_seen=?, "
                            "closed_on=NULL WHERE id=?",
                            [j.title, j.location, j.url, j.department, j.description, today, have[j.ext_id]])
            else:
                new += 1
                con.execute("INSERT INTO jobs (company, ats, ext_id, title, location, department, url, posted_on, "
                            "description, first_seen, last_seen, status) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'New')",
                            [name, ats, j.ext_id, j.title, j.location, j.department, j.url, j.posted_on or today,
                             j.description, today, today])
        gone = [i for e, i in have.items() if e not in seen]
        for i in gone:
            con.execute("UPDATE jobs SET closed_on = COALESCE(closed_on, ?) WHERE id = ?", [today, i])
        status = "ok" if found else "empty"
        err = None if found else "The board answered but lists no jobs. Normal if they aren't hiring; otherwise check the slug."
        con.execute("UPDATE companies SET fetch_status=?, fetch_error=?, last_fetched=?, jobs_found=? WHERE name=?",
                    [status, err, today, len(found), name])
    return {"company": name, "status": status, "error": err, "new": new, "closed": len(gone), "open": len(found)}


def refresh_all(names: list[str] | None = None, on_progress=None) -> list[dict]:
    comps = db.query("SELECT name, ats, ats_slug FROM companies WHERE COALESCE(ats, '') != ''")
    if names:
        comps = comps[comps["name"].isin(names)]
    out = []
    for i, c in enumerate(comps.itertuples(), 1):
        if on_progress:
            on_progress(i / max(len(comps), 1), c.name)
        out.append(refresh_company(c.name, c.ats, c.ats_slug))
    rescore()
    return out
