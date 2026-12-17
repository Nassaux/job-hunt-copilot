from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

import ui
from copilot import analytics as an
from copilot import config, db

cfg = config.load()
today = date.today()
hour = datetime.now().hour
hello = "Good morning" if hour < 12 else "Good afternoon" if hour < 19 else "Good evening"
owner = cfg["app"].get("owner")
ui.header(f"{hello}{', ' + owner if owner else ''} 👋", f"{cfg['app']['name']} · {today:%A %d %B %Y}")
ui.demo_banner()

a = ui.applications()
if a.empty:
    st.info("No applications yet. Add your first one on the **Applications** page, or import your spreadsheet there.")
    st.stop()
k = an.kpis(a, cfg)
goal = int(cfg["app"].get("weekly_goal") or 0)
jobs = db.query("SELECT j.*, c.priority FROM jobs j LEFT JOIN companies c ON c.name = j.company "
                "WHERE j.closed_on IS NULL AND j.in_scope = 1 AND j.score >= ?",
                [int(cfg["jobs"].get("min_score_to_show", 50))])
new_jobs = jobs[(jobs["status"] == "New")]
fresh = new_jobs[pd.to_datetime(new_jobs["first_seen"]) >= pd.Timestamp(today - timedelta(days=7))]

# ── KPIs ────────────────────────────────────────────────────────────────────
base = f"Based on the {k['n_mature']} applications older than {k['window']} days (recent ones haven't had time to get an answer)."
c = st.columns(6)
ui.metric(c[0], "Sent this week", f"{k['this_week']}" + (f" / {goal}" if goal else ""), f"{k['last_week']} last week",
          "Applications sent since Monday, against your weekly goal (Settings)")
ui.metric(c[1], "In interviews", k["active_interviews"], f"{k['offers']} offer" + ("s" if k["offers"] != 1 else ""),
          "Active applications that reached an interview stage")
ui.metric(c[2], "Answer rate", ui.pct(k["answer_rate"]), f"apps older than {k['window']}d",
          f"Share that got a real answer (rejection, interview…). {base}")
ui.metric(c[3], "Interview rate", ui.pct(k["interview_rate"]), f"apps older than {k['window']}d",
          f"Share that reached '{cfg['pipeline']['interview_from']}' or further. {base}")
ui.metric(c[4], "Days to answer", "—" if k["median_reply"] is None else f"{k['median_reply']:.0f}", "median",
          "Median days between applying and the first answer")
ui.metric(c[5], "New matching jobs", len(fresh), f"{len(new_jobs)} not reviewed",
          "Found on career sites in the last 7 days, matching your search and scoring at least "
          f"{cfg['jobs'].get('min_score_to_show', 50)}")

# ── Today's focus | New matching jobs ───────────────────────────────────────
left, right = st.columns([5, 6], gap="large")
with left:
    st.subheader("🎯 Today's focus")
    with st.container(height=300, border=True):
        def when(d) -> str:
            n = (pd.Timestamp(d).date() - today).days
            return ("<b style='color:#c2410c'>overdue</b>" if n < 0 else "<b>today</b>" if n == 0 else "tomorrow"
                    if n == 1 else pd.Timestamp(d).strftime("%a %d %b"))

        def line(icon, html):
            st.markdown(f"<div class='focus'>{icon} {html}</div>", unsafe_allow_html=True)

        items = 0
        tasks = db.query("SELECT * FROM tasks WHERE done = 0 AND due IS NOT NULL AND due <= ? ORDER BY due",
                         [(today + timedelta(days=2)).isoformat()])
        for t in tasks.itertuples():
            n = (pd.Timestamp(t.due).date() - today).days
            tag = ":orange[**overdue**]" if n < 0 else "**today**" if n == 0 else "tomorrow" if n == 1 else f"{pd.Timestamp(t.due):%a %d %b}"
            if st.checkbox(f"{t.title} · {tag}" + (f" · {t.company}" if t.company else ""), key=f"task_{t.id}"):
                db.update("tasks", t.id, {"done": 1})
                st.rerun()
            items += 1

        steps = a[(a["eff_status"] == "Active") & a["next_step_date"].notna()]
        steps = steps[pd.to_datetime(steps["next_step_date"]) <= pd.Timestamp(today + timedelta(days=3))]
        for r in steps.sort_values("next_step_date").itertuples():
            line("📅", f"{r.next_step or 'Next step'}: <b>{r.company}</b> <small>{r.role}</small> · {when(r.next_step_date)}")
            items += 1

        fu_days, ghost = int(cfg["pipeline"]["follow_up_after_days"]), int(cfg["pipeline"]["ghost_after_days"])
        fu = a[(a["eff_status"] == "Active") & (a["stage_idx"] == 0) & (a["first_response"].isna())
               & (a["idle_days"] >= fu_days) & (a["idle_days"] < ghost)].sort_values("idle_days", ascending=False)
        for r in fu.head(4).itertuples():
            line("✉️", f"Follow up with <b>{r.company}</b> <small>{r.role}</small> · no news for {r.idle_days} days")
            items += 1
        if len(fu) > 4:
            st.caption(f"…and {len(fu) - 4} more follow-ups (Applications page, filter 'Applied').")

        ppl = db.query("SELECT name, company FROM contacts WHERE next_follow_up IS NOT NULL AND next_follow_up <= ?",
                       [today.isoformat()])
        for p in ppl.itertuples():
            line("🤝", f"Get back to <b>{p.name}</b> <small>{p.company}</small>")
            items += 1

        n_mail = int(db.scalar("SELECT COUNT(*) FROM inbox WHERE state = 'to review'") or 0)
        if n_mail:
            st.page_link("views/inbox.py", label=f"{n_mail} job emails to review", icon="📬")
            items += 1
        broken = db.query("SELECT name FROM companies WHERE fetch_status = 'broken'")["name"].tolist()
        if broken:
            st.page_link("views/jobs.py", label=f"{len(broken)} career site{'s' if len(broken) > 1 else ''} broken: "
                         f"{', '.join(broken[:3])}", icon="🩺")
            items += 1
        if goal and k["this_week"] < goal:
            line("🎯", f"{goal - k['this_week']} more applications to reach this week's goal")
            items += 1
        if not items:
            st.markdown("Nothing urgent. Good moment to look at new jobs →")

with right:
    st.subheader("✨ New matching jobs")
    top = new_jobs.sort_values(["score", "first_seen"], ascending=False).head(8)
    if top.empty:
        st.container(height=300, border=True).caption("No new matches. Refresh career sites on the Jobs page.")
    else:
        st.dataframe(top[["score", "title", "company", "location", "url"]], hide_index=True, height=300, width="stretch",
                     column_config={
                         "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d", width="small"),
                         "title": "Job", "company": "Company", "location": "Location",
                         "url": st.column_config.LinkColumn("Link", display_text="open", width="small")})

# ── Weekly activity | Funnel ────────────────────────────────────────────────
left, right = st.columns([5, 6], gap="large")
with left:
    st.subheader("📅 Applications per week")
    ui.weekly_chart(a, "Outcome", weeks=10, height=210)
with right:
    st.subheader("🪜 Funnel")
    ui.funnel_chart(an.funnel(a, config.stages()), height=210)
    st.page_link("views/applications.py", label="Full analytics", icon="📊")
