"""Shared Streamlit pieces: spreadsheet-style tables that save as you type, chart style, common charts."""
from __future__ import annotations

from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from copilot import analytics as an
from copilot import config, db

# ── look ────────────────────────────────────────────────────────────────────
FONT = "Source Sans Pro, sans-serif"
INK, INK2, GRID, AXIS = "#1d2433", "#6b7280", "#eef0f3", "#c9ced6"
BLUE, PALE = "#2f6fdf", "#c9dcf7"
SERIES = ["#2f6fdf", "#f07b3f", "#13a37a", "#e0a100", "#d45d9e", "#6a4ce2", "#2bb3c0", "#9aa0a8"]
STATUS_ICON = {"ok": "✅ OK", "empty": "⚠️ Empty", "broken": "❌ Broken", None: "➖ Not set"}


CSS = """
<style>
.block-container {padding-top: 2.2rem; padding-bottom: 1rem;}
h1 {font-size: 2rem !important; padding-bottom: .2rem !important;}
h3 {font-size: 1.25rem !important;}
.focus {font-size: .95rem; line-height: 1.45; margin: .15rem 0 .45rem 0;}
.focus small {color: #6b7280;}
</style>
"""


def header(title: str, sub: str | None = None):
    st.markdown(CSS, unsafe_allow_html=True)
    st.title(title)
    if sub:
        st.caption(sub)


def metric(col, label, value, note=None, help=None):
    col.metric(label, value, note, delta_color="off", delta_arrow="off", border=True, help=help)


def demo_banner():
    if config.DEMO:
        st.info("**Live demo running in your browser**, with fictional companies and people. Click around and edit "
                "anything: nothing is saved, and reloading the page starts over. Fetching real jobs and reading Gmail "
                f"work in the version you [download from GitHub]({config.REPO_URL}).", icon="🧪")
        return
    if int(db.scalar("SELECT COUNT(*) FROM companies WHERE website LIKE '%.example'") or 0):
        st.info("You're looking at **demo data** (fictional companies and people). "
                "When you're ready, go to ⚙️ Settings → Data → *Start with an empty database*.", icon="🧪")


def show(chart, height: int | None = None):
    if height:
        chart = chart.properties(height=height)
    st.altair_chart(
        chart.configure_axis(labelColor=INK2, titleColor=INK2, gridColor=GRID, domainColor=AXIS, tickColor=AXIS,
                             labelFont=FONT, titleFont=FONT, labelFontSize=12, titleFontSize=12,
                             titleFontWeight="normal", labelLimit=240)
        .configure_view(stroke=None)
        .configure_legend(labelFont=FONT, titleFont=FONT, labelColor=INK, titleColor=INK2, labelFontSize=12,
                          orient="top", symbolType="square", symbolSize=120, title=None)
        .configure_text(font=FONT),
        theme=None, width="stretch")


def offline_note(what: str = "This"):
    """Caption shown next to features that need the internet, in the browser demo."""
    if config.DEMO:
        st.caption(f"🔌 {what} works in the [downloadable version]({config.REPO_URL}), not in the browser demo.")


def pct(v, digits=0) -> str:
    return "—" if v is None or pd.isna(v) else f"{v:.{digits}%}"


# ── data ────────────────────────────────────────────────────────────────────
def applications() -> pd.DataFrame:
    return an.prepare(db.query("SELECT * FROM applications"))


def to_dates(df: pd.DataFrame, cols) -> pd.DataFrame:
    for c in cols:
        if c in df:
            df[c] = pd.to_datetime(df[c], errors="coerce").dt.date
    return df


def editable_table(df: pd.DataFrame, table: str, key: str, column_config: dict, required: str,
                   column_order=None, defaults: dict | None = None, transform=None, **kw):
    """A spreadsheet-like table: edits, new rows and deleted rows are saved to the database right away.

    df must contain an 'id' column (hidden). `required` is the column a new row needs before it's saved.
    `transform(changes, old_row_or_None) -> changes` lets a page add side effects (e.g. stamp a date).
    """
    ver = st.session_state.get(f"_{key}_v", 0)
    wkey = f"{key}_{ver}"
    shown = df.reset_index(drop=True)

    def save():
        state = st.session_state.get(wkey) or {}
        changed = False
        for pos, ch in (state.get("edited_rows") or {}).items():
            old = shown.loc[int(pos)].to_dict()
            ch = transform(dict(ch), old) if transform else ch
            db.update(table, int(old["id"]), ch)
            changed = True
        added = state.get("added_rows") or []
        ready = [r for r in added if str(r.get(required) or "").strip()]
        for row in ready:
            row = {**(defaults or {}), **{k: v for k, v in row.items() if v not in (None, "")}}
            db.insert(table, transform(row, None) if transform else row)
            changed = True
        for pos in state.get("deleted_rows") or []:
            db.delete(table, int(shown.loc[int(pos), "id"]))
            changed = True
        # Start a fresh editor so it shows exactly what's stored, unless a new row is still being filled in.
        if changed and len(ready) == len(added):
            st.session_state[f"_{key}_v"] = ver + 1
        if changed:
            st.toast("Saved", icon="💾")

    return st.data_editor(shown, key=wkey, column_config={"id": None, **column_config}, column_order=column_order,
                          hide_index=True, num_rows="dynamic", on_change=save, width="stretch", **kw)


def application_columns() -> dict:
    """Column setup for the applications table, built from the settings (stages, statuses, custom fields)."""
    cc = {
        "company": st.column_config.TextColumn("Company", required=True, pinned=True),
        "role": st.column_config.TextColumn("Role", width="medium"),
        "applied_on": st.column_config.DateColumn("Applied on", format="DD MMM YY"),
        "stage": st.column_config.SelectboxColumn("Stage", options=config.stages(), help="Furthest stage reached"),
        "status": st.column_config.SelectboxColumn("Status", options=config.statuses()),
        "outcome": st.column_config.TextColumn("Outcome", disabled=True,
                                               help="Calculated: includes auto-ghosting after "
                                                    f"{config.get('pipeline.ghost_after_days')} quiet days"),
        "age_days": st.column_config.NumberColumn("Days", disabled=True, help="Days since you applied"),
        "last_update": st.column_config.DateColumn("Last update", format="DD MMM YY",
                                                   help="Set automatically when stage or status changes"),
        "first_response": st.column_config.DateColumn("First answer", format="DD MMM YY",
                                                      help="Date of the first real answer (used for 'days to answer')"),
        "next_step": st.column_config.TextColumn("Next step"),
        "next_step_date": st.column_config.DateColumn("Next step on", format="DD MMM YY"),
        "link": st.column_config.LinkColumn("Link", display_text="open"),
        "contact": st.column_config.TextColumn("Contact"),
        "notes": st.column_config.TextColumn("Notes", width="large"),
    }
    for f in config.app_fields():
        t, lab = f.get("type"), f["label"]
        cc[f["key"]] = {
            "choice": lambda: st.column_config.SelectboxColumn(lab, options=f.get("options") or []),
            "number": lambda: st.column_config.NumberColumn(lab, step=1),
            "date": lambda: st.column_config.DateColumn(lab, format="DD MMM YY"),
            "yesno": lambda: st.column_config.CheckboxColumn(lab),
            "link": lambda: st.column_config.LinkColumn(lab, display_text="open"),
        }.get(t, lambda: st.column_config.TextColumn(lab))()
    return cc


def stamp_application(changes: dict, old: dict | None) -> dict:
    """Side effects when an application row is saved: date stamps, and create the company if it's new."""
    if old is not None and ({"stage", "status"} & set(changes)) and "last_update" not in changes:
        changes["last_update"] = date.today().isoformat()
    if old is None:
        changes.setdefault("applied_on", date.today().isoformat())
        changes.setdefault("last_update", changes.get("applied_on"))
    name = changes.get("company")
    if name and not db.scalar("SELECT 1 FROM companies WHERE name = ?", [name]):
        db.insert("companies", {"name": name})
    return changes


# ── charts used on more than one page ──────────────────────────────────────
def color_groups(a: pd.DataFrame, by: str):
    """(group column, domain, colours) for 'Outcome' or any comparable field."""
    if by == "Outcome":
        present = [o for o in an.OUTCOMES if o in set(a["outcome"])]
        return a["outcome"], present, [an.OUTCOME_COLORS[an.OUTCOMES.index(o)] for o in present]
    field = an.compare_fields()[by]
    g = an.top_groups(an.group_values(a, field))
    dom = an.group_order(g.value_counts().index, field)
    rng = [SERIES[i % (len(SERIES) - 1)] for i in range(len(dom))]
    for i, v in enumerate(dom):
        if v in ("Other", "Not filled"):
            rng[i] = "#c9ced6" if v == "Other" else "#e5e7eb"
    return g, dom, rng


def weekly_chart(a: pd.DataFrame, by: str = "Outcome", weeks: int | None = None, height: int = 320):
    """Applications per week (starting Monday), stacked by outcome or any field, total on top."""
    if weeks:
        a = a[a["week"] >= a["week"].max() - pd.Timedelta(weeks=weeks - 1)]
    a = a.copy()
    a["grp"], dom, rng = color_groups(a, by)
    wk = a.groupby(["week", "grp"]).size().reset_index(name="count")
    wk["o"] = wk["grp"].map({v: i for i, v in enumerate(dom)})
    tot = wk.groupby("week")["count"].sum().reset_index()
    x = alt.X("yearmonthdate(week):O", title=None, axis=alt.Axis(labelAngle=0, format="%d %b"))
    bars = alt.Chart(wk).mark_bar(stroke="white", strokeWidth=1.5, cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
        x=x, y=alt.Y("count:Q", title="Applications", axis=alt.Axis(tickMinStep=1)),
        color=alt.Color("grp:N", scale=alt.Scale(domain=dom, range=rng), sort=dom), order="o:Q",
        tooltip=[alt.Tooltip("yearmonthdate(week):T", title="Week of", format="%d %b %Y"),
                 alt.Tooltip("grp:N", title=by), alt.Tooltip("count:Q", title="Applications")])
    labels = alt.Chart(tot).mark_text(dy=-8, fontSize=12, color=INK).encode(x=x, y="count:Q", text="count:Q")
    show(bars + labels, height)


def funnel_chart(f: pd.DataFrame, height: int | None = None):
    f = f.copy()
    f["label"] = f.apply(lambda r: f"{r['reached']}  ·  {pct(r['of_applied'])}"
                         + (f"  ({pct(r['of_previous'])} of previous)" if pd.notna(r["of_previous"]) else ""), axis=1)
    f["shade"] = range(len(f))
    y = alt.Y("stage:N", sort=list(f["stage"]), title=None, axis=alt.Axis(ticks=False, domain=False))
    bars = alt.Chart(f).mark_bar(cornerRadiusEnd=3, height=20).encode(
        y=y, x=alt.X("reached:Q", title=None, axis=None, scale=alt.Scale(domain=[0, f["reached"].max() * 1.6 or 1])),
        color=alt.Color("shade:Q", scale=alt.Scale(range=[BLUE, "#9fc0f2"]), legend=None),
        tooltip=[alt.Tooltip("stage:N", title="Stage"), alt.Tooltip("reached:Q", title="Reached"),
                 alt.Tooltip("of_applied:Q", title="Of applied", format=".0%"),
                 alt.Tooltip("of_previous:Q", title="Of previous stage", format=".0%")])
    text = alt.Chart(f).mark_text(align="left", dx=6, fontSize=12, color=INK).encode(y=y, x="reached:Q", text="label:N")
    show(bars + text, height or 32 * len(f) + 20)
