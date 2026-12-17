import io
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

import ui
from copilot import analytics as an
from copilot import config, db

ui.header("📨 Applications", "Your tracker works like a spreadsheet: edit any cell, it saves by itself. "
          "Add or remove columns in ⚙️ Settings → Columns.")
cfg = config.load()
fields = config.app_fields()

tab_list, tab_stats = st.tabs(["📋 Tracker", "📊 Analytics"])

# ════════════════════════════════════════════════════════════════════════════ tracker
with tab_list:
    raw = db.query("SELECT * FROM applications ORDER BY applied_on DESC, id DESC")
    prep = an.prepare(raw)
    df = raw.merge(prep[["id", "outcome", "age_days", "eff_status"]], on="id", how="left") if not prep.empty else \
        raw.assign(outcome=None, age_days=None, eff_status=raw.get("status"))
    df["outcome"] = df["outcome"].fillna("Not sent yet")

    c1, c2, c3, c4 = st.columns([3, 2, 3, 2])
    q = c1.text_input("Search", placeholder="company, role, notes…", label_visibility="collapsed")
    show = c2.segmented_control("Show", ["Open", "Closed", "All"], default="Open", label_visibility="collapsed") or "All"
    stages = c3.multiselect("Stage", config.stages(), placeholder="Any stage", label_visibility="collapsed")
    with c4.popover("➕ New application", width="stretch"):
        with st.form("new_app", clear_on_submit=True, border=False):
            comp = st.selectbox("Company", db.query("SELECT name FROM companies ORDER BY name")["name"].tolist(),
                                index=None, accept_new_options=True, placeholder="Pick or type a new one")
            role = st.text_input("Role")
            applied = st.date_input("Applied on", date.today())
            link = st.text_input("Job link")
            extra = {}
            for f in fields:
                if f.get("type") == "choice":
                    extra[f["key"]] = st.selectbox(f["label"], f.get("options") or [], index=None)
            if st.form_submit_button("Add", type="primary") and comp:
                db.insert("applications", ui.stamp_application(
                    {"company": comp, "role": role, "applied_on": applied.isoformat(), "stage": config.stages()[0],
                     "status": "Active", "link": link, **extra}, None))
                st.toast(f"Added {comp}", icon="✅")
                st.rerun()

    view = df
    if q:
        hay = view.astype(str).agg(" ".join, axis=1).str.lower()
        view = view[hay.str.contains(q.lower(), regex=False)]
    if show == "Open":
        view = view[view["eff_status"].fillna("Active") == "Active"]
    elif show == "Closed":
        view = view[view["eff_status"].fillna("Active") != "Active"]
    if stages:
        view = view[view["stage"].isin(stages)]

    for f in fields:
        if f.get("type") == "yesno" and f["key"] in view:
            view[f["key"]] = view[f["key"]].fillna(0).astype(float).astype(bool)
        if f.get("type") == "date":
            view = ui.to_dates(view, [f["key"]])
    view = ui.to_dates(view, ["applied_on", "last_update", "first_response", "next_step_date"])
    text_cols = ["role", "next_step", "link", "contact", "notes", *[f["key"] for f in fields if f.get("type") in (None, "text", "link")]]
    view[[c for c in text_cols if c in view]] = view[[c for c in text_cols if c in view]].fillna("")
    order = ["company", "role", "applied_on", "stage", "status", "outcome", "age_days", "next_step", "next_step_date",
             *[f["key"] for f in fields], "first_response", "last_update", "link", "contact", "notes"]
    st.caption(f"{len(view)} of {len(df)} applications · 'Outcome' and 'Days' are calculated · "
               "select a row and press Delete to remove it")
    ui.editable_table(view, "applications", "apps", ui.application_columns(), required="company",
                      column_order=order, transform=ui.stamp_application, height=560,
                      defaults={"stage": config.stages()[0], "status": "Active"})

    with st.expander("⬆️ Import from a spreadsheet (CSV or Excel)"):
        st.caption("Columns are matched by name (e.g. 'Company', 'Role', 'Applied on', 'Status', 'Source'…). "
                   "Unknown columns are ignored. Download the template to see the expected names.")
        names = {"company": "Company", "role": "Role", "applied_on": "Applied on", "stage": "Stage", "status": "Status",
                 "first_response": "First answer", "next_step": "Next step", "next_step_date": "Next step on",
                 "link": "Link", "contact": "Contact", "notes": "Notes", **{f["key"]: f["label"] for f in fields}}
        st.download_button("Template (CSV)", pd.DataFrame(columns=list(names.values())).to_csv(index=False),
                           "applications_template.csv", "text/csv")
        up = st.file_uploader("File", type=["csv", "xlsx"], label_visibility="collapsed")
        if up:
            data = pd.read_csv(up) if up.name.endswith(".csv") else pd.read_excel(up)
            synonyms = {"applied_on": ["applied", "date applied", "application date", "date"],
                        "role": ["position", "job title", "title", "job"], "link": ["url", "job link"],
                        "first_response": ["response date", "answer date"]}
            lookup = {}
            for key, label in names.items():
                for alias in [key, label, *synonyms.get(key, [])]:
                    lookup[alias.lower().strip()] = key
            mapped = {c: lookup[c.lower().strip()] for c in data.columns if c.lower().strip() in lookup}
            st.write("Matched columns:", ", ".join(f"{c} → {names[k]}" for c, k in mapped.items()) or "none")
            if "company" not in mapped.values():
                st.error("I need at least a 'Company' column.")
            elif st.button(f"Import {len(data)} rows", type="primary"):
                for r in data.rename(columns=mapped)[list(mapped.values())].to_dict("records"):
                    r = {k: v for k, v in r.items() if pd.notna(v)}
                    r.setdefault("stage", config.stages()[0])
                    r.setdefault("status", "Active")
                    db.insert("applications", ui.stamp_application(r, None))
                st.success("Imported.")
                st.rerun()

# ════════════════════════════════════════════════════════════════════════════ analytics
with tab_stats:
    a = ui.applications()
    if len(a) < 3:
        st.info("Analytics appear once you have a few sent applications.")
        st.stop()
    k = an.kpis(a, cfg)
    W, MIN_N = k["window"], int(cfg["analytics"].get("min_group_size", 5))
    m = an.mature(a, W)
    FIELDS = an.compare_fields(cfg)
    usable = [l for l, f in FIELDS.items() if an.group_values(a, f).nunique() >= 2]
    auto = str(cfg["analytics"].get("mature_after_days")).lower() == "auto"

    c = st.columns(7)
    ui.metric(c[0], "Sent", k["n"], f"+{k['this_week']} this week")
    ui.metric(c[1], "Waiting", k["waiting"], "too recent to judge",
              help=f"Open, and less than {cfg['pipeline']['ghost_after_days']} days without news")
    ui.metric(c[2], "Answer rate", ui.pct(k["answer_rate"]), f"of {k['n_mature']} mature",
              help="Got a real answer: a rejection, an interview or an offer")
    ui.metric(c[3], "Interview rate", ui.pct(k["interview_rate"]), f"of {k['n_mature']} mature",
              help=f"Reached '{cfg['pipeline']['interview_from']}' or further")
    ui.metric(c[4], "Rejected", ui.pct(k["reject_rate"]), f"of {k['n_mature']} mature")
    ui.metric(c[5], "Ghosted", ui.pct(k["ghost_rate"]), f"of {k['n_ghost_base']} older than {cfg['pipeline']['ghost_after_days']}d",
              help="No news for pipeline.ghost_after_days, or marked Ghosted. Only counts applications at least that old.")
    ui.metric(c[6], "Days to answer", "—" if k["median_reply"] is None else f"{k['median_reply']:.0f}", "median")
    st.caption(f"ℹ️ **Counts use every application; rates only use mature ones**, sent at least **{W} days** ago "
               + (f"(auto: by then {cfg['analytics'].get('mature_quantile', 0.8):.0%} of your answers had arrived)" if auto
                  else "(fixed in Settings)")
               + ". Otherwise your latest applications, which haven't had time to get an answer, would pull every rate down.")
    st.divider()

    # ── Q1 weekly volume (same as Job Hunt OS's first chart) ────────────────
    st.subheader("📅 How much am I applying, and what happened?")
    by = st.segmented_control("Colour by", ["Outcome", *usable], default="Outcome", key="w_by") or "Outcome"
    ui.weekly_chart(a, by, height=330)
    if by == "Outcome":
        st.caption(" · ".join(f"**{o}**: {an.OUTCOME_HELP[o].replace('pipeline.ghost_after_days', str(cfg['pipeline']['ghost_after_days']) + ' days').replace('pipeline.interview_from', repr(cfg['pipeline']['interview_from']))}"
                              for o in an.OUTCOMES if o in set(a["outcome"])))
    st.divider()

    # ── Q2 funnel ───────────────────────────────────────────────────────────
    st.subheader("🪜 How far do my applications get?")
    base = st.segmented_control("Applications", [f"Mature only (older than {W} days)", "All"],
                                default=f"Mature only (older than {W} days)", key="f_base",
                                help="Mature only gives fair conversion rates; All shows every application, "
                                     "including recent ones that may still move.")
    fa = m if base and base.startswith("Mature") else a
    f = an.funnel(fa, config.stages())
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown("**Reached each stage**")
        ui.funnel_chart(f)
    with right:
        st.markdown("**Where processes stopped**")
        stop = f.melt(id_vars="stage", value_vars=["rejected_here", "ghosted_here", "withdrawn_here", "still_here"],
                      var_name="what", value_name="n")
        stop["what"] = stop["what"].map({"rejected_here": "Rejected", "ghosted_here": "Ghosted",
                                         "withdrawn_here": "Withdrawn", "still_here": "Still in play"})
        stop = stop[stop["n"] > 0]
        dom = ["Rejected", "Ghosted", "Withdrawn", "Still in play"]
        ui.show(alt.Chart(stop).mark_bar(height=20, stroke="white", strokeWidth=1).encode(
            y=alt.Y("stage:N", sort=config.stages(), title=None, axis=alt.Axis(ticks=False, domain=False)),
            x=alt.X("n:Q", title="Applications", axis=alt.Axis(tickMinStep=1)),
            color=alt.Color("what:N", scale=alt.Scale(domain=dom, range=["#f07b3f", "#9aa0a8", "#cfc6ff", "#2f6fdf"])),
            tooltip=["stage", "what", "n"]), 32 * len(f) + 40)
    st.divider()

    # ── Q3 by variable ──────────────────────────────────────────────────────
    st.subheader("🧭 Which kinds of applications work best?")
    c1, c2 = st.columns([5, 2])
    var = c1.pills("Compare by", usable, default=usable[0] if usable else None, key="g_var")
    metric = c2.segmented_control("Rate", ["Answer rate", "Interview rate"], default="Answer rate", key="g_metric") or "Answer rate"
    if var:
        field = FIELDS[var]
        t = an.by_group(a, field, W)
        order = list(t["value"])
        g = a.assign(v=an.top_groups(an.group_values(a, field)))
        mix = g.groupby(["v", "outcome"]).size().reset_index(name="n")
        mix["o"] = mix["outcome"].map({o: i for i, o in enumerate(an.OUTCOMES)})
        present = [o for o in an.OUTCOMES if o in set(mix["outcome"])]
        ys = alt.Y("v:N", sort=order, title=None, axis=alt.Axis(ticks=False, domain=False))
        H = 36 * len(order) + 50
        left, right = st.columns(2, gap="large")
        with left:
            st.markdown("**Applications sent, by outcome**")
            bars = alt.Chart(mix).mark_bar(height=20, stroke="white", strokeWidth=1.5).encode(
                y=ys, x=alt.X("n:Q", title="Applications", axis=alt.Axis(tickMinStep=1)),
                color=alt.Color("outcome:N", scale=alt.Scale(domain=present, range=[an.OUTCOME_COLORS[an.OUTCOMES.index(o)] for o in present])),
                order="o:Q", tooltip=[alt.Tooltip("v:N", title=var), "outcome:N", alt.Tooltip("n:Q", title="Applications")])
            tot = alt.Chart(t.rename(columns={"value": "v"})).mark_text(align="left", dx=5, color=ui.INK).encode(y=ys, x="sent:Q", text="sent:Q")
            ui.show(bars + tot, H)
        with right:
            col = "answer_rate" if metric == "Answer rate" else "interview_rate"
            st.markdown(f"**{metric}** (mature applications)")
            r = t.rename(columns={"value": "v"}).copy()
            r["rate"] = r[col].fillna(0)
            r["enough"] = r["mature"] >= MIN_N
            r["txt"] = r.apply(lambda x: f"{x['rate']:.0%} of {x['mature']}" if x["mature"] else "too recent", axis=1)
            avg = float(m["answered" if col == "answer_rate" else "reached_interview"].mean()) if len(m) else None
            ch = alt.Chart(r).mark_bar(height=20, cornerRadiusEnd=3).encode(
                y=ys, x=alt.X("rate:Q", scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format="%", tickCount=5), title=None),
                color=alt.condition("datum.enough", alt.value(ui.BLUE), alt.value(ui.PALE)),
                tooltip=[alt.Tooltip("v:N", title=var), alt.Tooltip("rate:Q", title=metric, format=".0%"),
                         alt.Tooltip("mature:Q", title="Mature applications")])
            ch += alt.Chart(r).mark_text(align="left", dx=5, color=ui.INK).encode(y=ys, x="rate:Q", text="txt:N")
            if avg is not None:
                ch += alt.Chart(pd.DataFrame({"x": [avg]})).mark_rule(strokeDash=[4, 4], color=ui.INK2).encode(x="x:Q")
            ui.show(ch, H)
        st.caption(f"Dashed line = your overall {metric.lower()} ({ui.pct(avg)}). Pale bars = fewer than {MIN_N} "
                   "mature applications: a hint, not a conclusion.")
        with st.expander("Table view"):
            st.dataframe(t.rename(columns={"value": var}), hide_index=True, width="stretch", column_config={
                "sent": "Sent", "last_30d": "Last 30 days", "interviewed": "Interviewed", "rejected": "Rejected",
                "ghosted": "Ghosted", "waiting": "Waiting",
                "mature": st.column_config.NumberColumn("Mature", help=f"Older than {W} days: the base of the rates"),
                "answer_rate": st.column_config.ProgressColumn("Answer rate", min_value=0, max_value=1, format="percent"),
                "interview_rate": st.column_config.ProgressColumn("Interview rate", min_value=0, max_value=1, format="percent"),
                "median_reply": st.column_config.NumberColumn("Median days to answer", format="%.0f")})
    st.divider()

    # ── Q4 trend by cohort ──────────────────────────────────────────────────
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("📈 Am I getting better?")
        st.caption(f"Rate for the applications sent each week. Pale weeks are less than {W} days old: their rate "
                   "will still go up as answers arrive, so don't compare them yet.")
        co = an.cohorts(a, W)
        col = "answered" if metric == "Answer rate" else "interviewed"
        co["state"] = co["mature"].map({True: "Mature", False: "Still maturing"})
        x = alt.X("yearmonthdate(week):O", title=None, axis=alt.Axis(labelAngle=0, format="%d %b"))
        ch = alt.Chart(co).mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
            x=x, y=alt.Y(f"{col}:Q", title=metric, axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
            color=alt.Color("state:N", scale=alt.Scale(domain=["Mature", "Still maturing"], range=[ui.BLUE, ui.PALE])),
            tooltip=[alt.Tooltip("yearmonthdate(week):T", title="Week of", format="%d %b"),
                     alt.Tooltip(f"{col}:Q", title=metric, format=".0%"), alt.Tooltip("sent:Q", title="Sent")])
        ch += alt.Chart(co).mark_text(dy=-7, fontSize=11, color=ui.INK2).encode(x=x, y=f"{col}:Q", text="sent:Q")
        ui.show(ch, 280)
        st.caption("Number above each bar = applications sent that week.")

    # ── Q5 speed ────────────────────────────────────────────────────────────
    with right:
        st.subheader("⏱️ How fast do companies answer?")
        ans = a[a["reply_days"].notna()].copy()
        if len(ans) < 3:
            st.info("Fill 'First answer' on answered applications to see this.")
        else:
            st.caption(f"Days between applying and the first answer. Half of the answers come within "
                       f"**{ans['reply_days'].median():.0f} days**; 80% within **{ans['reply_days'].quantile(.8):.0f}**.")
            ans["answer"] = ans["outcome"].where(ans["outcome"].isin(["Interviewed", "Offer"]), "Rejection / other")
            ans["answer"] = ans["answer"].replace({"Interviewed": "Interview", "Offer": "Interview"})
            ch = alt.Chart(ans).mark_bar(stroke="white", strokeWidth=1).encode(
                x=alt.X("reply_days:Q", bin=alt.Bin(step=2), title="Days after applying", axis=alt.Axis(format="d")),
                y=alt.Y("count():Q", title="Answers", axis=alt.Axis(tickMinStep=1)),
                color=alt.Color("answer:N", scale=alt.Scale(domain=["Interview", "Rejection / other"],
                                                            range=[ui.BLUE, "#f07b3f"])),
                tooltip=[alt.Tooltip("count():Q", title="Answers"), "answer:N"])
            ch += alt.Chart(pd.DataFrame({"x": [ans["reply_days"].median()]})).mark_rule(
                strokeDash=[4, 4], color=ui.INK).encode(x="x:Q")
            ui.show(ch, 280)
