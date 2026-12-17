"""Application analytics. Pure pandas (no Streamlit), so it can be tested and reused in a notebook.

One rule keeps the numbers honest over time:

    COUNTS use every application.      ("How many did I send this week?")
    RATES use only *mature* ones.       ("What share got an answer?")

An application sent 3 days ago hasn't had time to get an answer. Counting it in a rate drags the rate
down, more so the more you've applied lately, so your answer rate would seem to fall just because you
were busy. An application is mature once it's older than the day by which most answers arrive
(analytics.mature_after_days, "auto" = when 80% of your answers had arrived). The ghosted rate waits
for pipeline.ghost_after_days instead, since nobody can be "ghosted" before that.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from . import config

# Outcome of each application, best → worst → pending. Colours are fixed per outcome on every chart.
OUTCOMES = ["Offer", "Interviewed", "Rejected", "Ghosted", "Withdrawn", "Waiting"]
OUTCOME_COLORS = ["#0b8a5f", "#2f6fdf", "#f07b3f", "#9aa0a8", "#cfc6ff", "#c9dcf7"]
OUTCOME_HELP = {
    "Offer": "Reached the offer stage",
    "Interviewed": "Reached at least the first interview stage (pipeline.interview_from), whatever happened next",
    "Rejected": "Rejected before any interview",
    "Ghosted": "No answer after pipeline.ghost_after_days, or marked Ghosted",
    "Withdrawn": "You pulled out",
    "Waiting": "Still recent and still open",
}
CLOSED_STATUSES = {"Rejected", "Ghosted", "Withdrawn", "Offer accepted", "Offer declined"}


def _days(a, b) -> pd.Series:
    return (pd.to_datetime(a, errors="coerce") - pd.to_datetime(b, errors="coerce")).dt.days


def prepare(apps: pd.DataFrame, today: date | None = None, cfg: dict | None = None) -> pd.DataFrame:
    """Add the derived columns every chart uses. Rows without an applied_on date are left out (not sent yet)."""
    cfg = cfg or config.load()
    pipe = cfg["pipeline"]
    stages = list(pipe["stages"])
    first_int = stages.index(pipe.get("interview_from")) if pipe.get("interview_from") in stages else 1
    today = pd.Timestamp(today or date.today())
    a = apps.copy()
    a["applied"] = pd.to_datetime(a["applied_on"], errors="coerce")
    a = a[a["applied"].notna()].copy()
    if a.empty:
        return a
    a["stage"] = a["stage"].fillna(stages[0]).replace("", stages[0])
    a["status"] = a["status"].fillna("Active").replace("", "Active")
    a["stage_idx"] = a["stage"].map({s: i for i, s in enumerate(stages)}).fillna(0).astype(int)
    a["age_days"] = (today - a["applied"]).dt.days
    last = pd.to_datetime(a["last_update"], errors="coerce").fillna(a["applied"])
    a["idle_days"] = (today - last).dt.days

    auto_ghost = (a["status"] == "Active") & (a["idle_days"] >= int(pipe.get("ghost_after_days", 21)))
    a["eff_status"] = np.where(auto_ghost, "Ghosted", a["status"])
    a["reached_interview"] = a["stage_idx"] >= first_int
    a["is_offer"] = (a["stage_idx"] == len(stages) - 1) & (len(stages) > 1) | a["status"].str.startswith("Offer")
    a["answered"] = a["first_response"].notna() & (a["first_response"].astype(str).str.len() > 0) \
        | a["reached_interview"] | (a["status"] == "Rejected") | a["is_offer"]
    a["reply_days"] = _days(a["first_response"], a["applied"]).where(lambda s: s >= 0)

    a["outcome"] = np.select(
        [a["is_offer"], a["reached_interview"], a["eff_status"] == "Rejected", a["eff_status"] == "Ghosted",
         a["eff_status"] == "Withdrawn"],
        ["Offer", "Interviewed", "Rejected", "Ghosted", "Withdrawn"], default="Waiting")
    a["week"] = (a["applied"] - pd.to_timedelta(a["applied"].dt.weekday, unit="D")).dt.normalize()
    a["Weekday applied"] = a["applied"].dt.day_name()
    return a


def mature_window(a: pd.DataFrame, cfg: dict | None = None) -> int:
    """Days after which an application counts in the rates."""
    s = (cfg or config.load()).get("analytics", {})
    v = s.get("mature_after_days", "auto")
    if str(v).strip().lower() != "auto":
        return int(v)
    d = a["reply_days"].dropna() if "reply_days" in a else pd.Series(dtype=float)
    if len(d) < 8:          # not enough answers yet to learn from: two weeks is a common default
        return 14
    return int(min(30, max(7, round(d.quantile(float(s.get("mature_quantile", 0.8)))))))


def mature(a: pd.DataFrame, window: int) -> pd.DataFrame:
    return a[a["age_days"] >= window]


def kpis(a: pd.DataFrame, cfg: dict | None = None, today: date | None = None) -> dict:
    cfg = cfg or config.load()
    today = pd.Timestamp(today or date.today())
    w = mature_window(a, cfg)
    m = mature(a, w)
    ghost_days = int(cfg["pipeline"].get("ghost_after_days", 21))
    g = a[a["age_days"] >= ghost_days]
    wk0 = today - pd.Timedelta(days=today.weekday())
    rate = lambda s: float(s.mean()) if len(s) else None
    return {
        "window": w, "n": len(a), "n_mature": len(m), "n_ghost_base": len(g),
        "this_week": int((a["applied"] >= wk0).sum()),
        "last_week": int(((a["applied"] >= wk0 - pd.Timedelta(days=7)) & (a["applied"] < wk0)).sum()),
        "active_interviews": int(((a["eff_status"] == "Active") & a["reached_interview"]).sum()),
        "waiting": int((a["outcome"] == "Waiting").sum()),
        "offers": int(a["is_offer"].sum()),
        "answer_rate": rate(m["answered"]),
        "interview_rate": rate(m["reached_interview"]),
        "ghost_rate": rate(g["eff_status"] == "Ghosted"),
        "reject_rate": rate(m["eff_status"] == "Rejected"),
        "median_reply": float(a["reply_days"].median()) if a["reply_days"].notna().any() else None,
    }


def funnel(a: pd.DataFrame, stages: list[str]) -> pd.DataFrame:
    """One row per stage: how many reached it, conversion from the start and from the previous stage,
    and how many stopped there (and why)."""
    rows, prev = [], None
    n0 = len(a)
    for i, s in enumerate(stages):
        reached = int((a["stage_idx"] >= i).sum())
        here = a[a["stage_idx"] == i]
        rows.append({
            "stage": s, "reached": reached,
            "of_applied": reached / n0 if n0 else None,
            "of_previous": reached / prev if prev else None,
            "still_here": int((here["eff_status"] == "Active").sum()),
            "rejected_here": int((here["eff_status"] == "Rejected").sum()),
            "ghosted_here": int((here["eff_status"] == "Ghosted").sum()),
            "withdrawn_here": int((here["eff_status"] == "Withdrawn").sum()),
        })
        prev = reached
    return pd.DataFrame(rows)


def compare_fields(cfg: dict | None = None) -> dict[str, dict]:
    """label → field definition, for every field that can split the analytics."""
    cfg = cfg or config.load()
    out = {f["label"]: f for f in cfg["applications"]["fields"] if f.get("compare")}
    out["Weekday applied"] = {"key": "Weekday applied", "label": "Weekday applied", "type": "weekday"}
    return out


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def group_values(a: pd.DataFrame, field: dict) -> pd.Series:
    """The column to group by, cleaned: Yes/No for checkboxes, 'Fit 4' for numbers, 'Not filled' for blanks."""
    col = a[field["key"]] if field["key"] in a else pd.Series([None] * len(a), index=a.index)
    t = field.get("type")
    if t == "yesno":
        return col.map(lambda v: "Yes" if str(v).strip().lower() in ("1", "1.0", "true", "yes", "y", "x") else "No")
    if t == "number":
        num = pd.to_numeric(col, errors="coerce")
        short = field["label"].split(" (")[0]
        return num.map(lambda v: f"{short} {int(v)}" if pd.notna(v) else "Not filled")
    return col.map(lambda v: "Not filled" if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == ""
                   else str(v).strip())


def group_order(values, field: dict) -> list:
    vals = list(dict.fromkeys(values))
    tail = [v for v in ("Other", "Not filled") if v in vals]
    core = [v for v in vals if v not in tail]
    t = field.get("type")
    if t == "weekday":
        core = sorted(core, key=lambda v: WEEKDAYS.index(v) if v in WEEKDAYS else 9)
    elif t == "number":
        core = sorted(core, key=lambda v: -float(str(v).split(" ")[-1]) if str(v).split(" ")[-1].replace(".", "").isdigit() else 0)
    elif t == "choice" and field.get("options"):
        opts = list(field["options"])
        core = sorted(core, key=lambda v: opts.index(v) if v in opts else 99)
    elif t == "yesno":
        core = sorted(core, key=lambda v: 0 if v == "Yes" else 1)
    return core + tail


def top_groups(s: pd.Series, n: int = 7) -> pd.Series:
    """Keep the n most common values, fold the rest into 'Other' (charts stay readable)."""
    top = [v for v in s.value_counts().index if v != "Not filled"][:n]
    return s.where(s.isin(top) | (s == "Not filled"), "Other")


def by_group(a: pd.DataFrame, field: dict, window: int, today: date | None = None) -> pd.DataFrame:
    today = pd.Timestamp(today or date.today())
    g = a.assign(v=top_groups(group_values(a, field)))
    rows = []
    for val in group_order(g["v"].value_counts().index, field):
        s = g[g["v"] == val]
        m = s[s["age_days"] >= window]
        rows.append({
            "value": val, "sent": len(s),
            "last_30d": int((s["applied"] > today - pd.Timedelta(days=30)).sum()),
            "interviewed": int(s["reached_interview"].sum()),
            "rejected": int((s["outcome"] == "Rejected").sum()),
            "ghosted": int((s["outcome"] == "Ghosted").sum()),
            "waiting": int((s["outcome"] == "Waiting").sum()),
            "mature": len(m),
            "answer_rate": float(m["answered"].mean()) if len(m) else None,
            "interview_rate": float(m["reached_interview"].mean()) if len(m) else None,
            "median_reply": float(s["reply_days"].median()) if s["reply_days"].notna().any() else None,
        })
    return pd.DataFrame(rows)


def cohorts(a: pd.DataFrame, window: int, today: date | None = None) -> pd.DataFrame:
    """Per week applied: rates, and whether that week is mature yet (all its applications older than the window)."""
    today = pd.Timestamp(today or date.today())
    out = a.groupby("week").agg(sent=("id", "size"), answered=("answered", "mean"),
                                interviewed=("reached_interview", "mean")).reset_index()
    out["mature"] = (today - (out["week"] + pd.Timedelta(days=6))).dt.days >= window
    return out
