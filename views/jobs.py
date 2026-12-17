from datetime import date, timedelta

import pandas as pd
import streamlit as st

import ui
from copilot import companies as cmp
from copilot import config, db, fetchers, jobs

ui.header("💼 Jobs", "Fetched straight from the career sites of the companies in your database, then scored 1-100 "
          "against your search.")
cfg = config.load()
jc = cfg["jobs"]
today = date.today()

broken = db.query("SELECT name, fetch_error FROM companies WHERE fetch_status = 'broken'")
if len(broken):
    st.warning(f"**{len(broken)} career site{'s' if len(broken) > 1 else ''} broken:** {', '.join(broken['name'])}. "
               "See the 🩺 Sources tab.", icon="🩺")

all_jobs = db.query("SELECT j.*, c.priority FROM jobs j LEFT JOIN companies c ON c.name = j.company")
open_m = all_jobs[all_jobs["closed_on"].isna() & (all_jobs["in_scope"] == 1)]
c = st.columns([1, 1, 1, 1, 1.3])
ui.metric(c[0], "Open matches", len(open_m), f"of {int(all_jobs['closed_on'].isna().sum())} open jobs")
ui.metric(c[1], "Found this week", int((pd.to_datetime(open_m["first_seen"]) >= pd.Timestamp(today - timedelta(days=today.weekday()))).sum()),
          "matches")
ui.metric(c[2], "Not reviewed", int((open_m["status"] == "New").sum()), "status New")
ui.metric(c[3], "Boards watched", int(db.scalar("SELECT COUNT(*) FROM companies WHERE COALESCE(ats,'') != ''") or 0),
          f"{len(broken)} broken")
with c[4]:
    st.write("")
    if st.button("🔄 Refresh all career sites", type="primary", width="stretch", disabled=config.DEMO):
        bar = st.progress(0.0, "Starting…")
        res = jobs.refresh_all(on_progress=lambda p, n: bar.progress(p, f"Fetching {n}…"))
        bar.empty()
        new = sum(r["new"] for r in res)
        bad = [r["company"] for r in res if r["status"] == "broken"]
        st.toast(f"{new} new jobs, {sum(r['closed'] for r in res)} closed" + (f", {len(bad)} broken" if bad else ""), icon="🔄")
        st.rerun()
    st.caption(f"Last run: {db.scalar('SELECT MAX(last_fetched) FROM companies') or 'never'}")
    ui.offline_note("Fetching jobs")

tab_m, tab_s, tab_q = st.tabs(["✨ Matches", "🩺 Sources", "🔎 Search & scoring"])

# ════════════════════════════════════════════════════════════════════════════ matches
with tab_m:
    f1, f2, f3, f4 = st.columns([3, 2, 2, 2])
    q = f1.text_input("Search", placeholder="title, company, location…", label_visibility="collapsed")
    scope = f2.segmented_control("Jobs", ["Matches", "All open"], default="Matches", label_visibility="collapsed") or "Matches"
    status = f3.multiselect("Status", ["New", "Saved", "Applied", "Dismissed"], default=["New", "Saved"],
                            label_visibility="collapsed", placeholder="Any status")
    min_score = f4.slider("Min score", 0, 100, int(jc.get("min_score_to_show", 50)), label_visibility="collapsed",
                          help="Minimum score")
    v = all_jobs[all_jobs["closed_on"].isna()]
    if scope == "Matches":
        v = v[v["in_scope"] == 1]
    if status:
        v = v[v["status"].isin(status)]
    v = v[v["score"].fillna(0) >= min_score]
    if q:
        v = v[(v["title"] + " " + v["company"] + " " + v["location"].fillna("")).str.lower().str.contains(q.lower(), regex=False)]
    v = v.sort_values(["score", "first_seen"], ascending=False).reset_index(drop=True)
    v["age"] = (pd.Timestamp(today) - pd.to_datetime(v["posted_on"])).dt.days
    st.caption(f"{len(v)} jobs · change **Status** to *Applied* and the job is added to your applications · "
               f"'Fresh' = posted in the last {jc.get('fresh_days', 14)} days")

    jkey = f"jobs_tbl_{st.session_state.get('_jobs_v', 0)}"

    def status_changed():
        ed = st.session_state.get(jkey, {}).get("edited_rows", {})
        for pos, ch in ed.items():
            if "status" not in ch:
                continue
            j = shown.iloc[int(pos)]
            db.update("jobs", int(j["id"]), {"status": ch["status"]})
            if ch["status"] == "Applied" and not db.scalar("SELECT 1 FROM applications WHERE job_id = ?", [int(j["id"])]):
                db.insert("applications", ui.stamp_application(
                    {"company": j["company"], "role": j["title"], "stage": config.stages()[0], "status": "Active",
                     "link": j["url"], "job_id": int(j["id"]), "source": "Copilot",
                     "location": j["location"]}, None))
                st.toast(f"Added to applications: {j['company']}", icon="📨")
        st.session_state["_jobs_v"] = st.session_state.get("_jobs_v", 0) + 1

    shown = v
    st.data_editor(v, key=jkey, on_change=status_changed, hide_index=True, width="stretch", height=560,
                   column_order=["score", "status", "title", "company", "location", "age", "url", "score_reasons"],
                   disabled=["score", "title", "company", "location", "age", "url", "score_reasons"],
                   column_config={
                       "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d", width="small"),
                       "status": st.column_config.SelectboxColumn("Status", options=["New", "Saved", "Applied", "Dismissed"], width="small"),
                       "title": st.column_config.TextColumn("Job", width="medium"), "company": "Company", "location": "Location",
                       "age": st.column_config.NumberColumn("Posted", format="%d d ago", width="small"),
                       "url": st.column_config.LinkColumn("Link", display_text="open", width="small"),
                       "score_reasons": st.column_config.TextColumn("Why this score", width="large")})

# ════════════════════════════════════════════════════════════════════════════ sources
with tab_s:
    st.caption("One row per company with a job board. ✅ OK = jobs fetched · ⚠️ Empty = the board answers but lists "
               "nothing (fine if they aren't hiring, otherwise check the slug) · ❌ Broken = the fetch failed · "
               "⏳ = not refreshed for 7+ days. Fix ATS / slug on the Companies page.")
    src = db.query("SELECT name, ats, ats_slug, careers_url, fetch_status, jobs_found, last_fetched, fetch_error "
                   "FROM companies ORDER BY CASE fetch_status WHEN 'broken' THEN 0 WHEN 'empty' THEN 1 ELSE 2 END, name")
    stale = pd.to_datetime(src["last_fetched"]) < pd.Timestamp(today - timedelta(days=7))
    src["health"] = src["fetch_status"].map(lambda s: ui.STATUS_ICON.get(s if isinstance(s, str) else None))
    src.loc[stale & src["fetch_status"].notna(), "health"] = "⏳ Stale"
    st.dataframe(src[src["ats"].fillna("") != ""], hide_index=True, width="stretch",
                 column_order=["health", "name", "ats", "ats_slug", "jobs_found", "last_fetched", "fetch_error", "careers_url"],
                 column_config={"health": "Health", "name": "Company", "ats": "ATS", "ats_slug": "Slug",
                                "jobs_found": "Jobs", "last_fetched": "Last fetched",
                                "fetch_error": st.column_config.TextColumn("Problem", width="large"),
                                "careers_url": st.column_config.LinkColumn("Careers page", display_text="open")})
    c1, c2, c3 = st.columns([3, 1, 1])
    one = c1.selectbox("Refresh one company", src[src["ats"].fillna("") != ""]["name"], index=None,
                       placeholder="Refresh one company…", label_visibility="collapsed")
    if c2.button("Refresh", disabled=not one or config.DEMO, width="stretch"):
        r = src[src["name"] == one].iloc[0]
        res = jobs.refresh_company(one, r["ats"], r["ats_slug"])
        jobs.rescore()
        st.toast(f"{one}: {res['status']} · {res['open']} open, {res['new']} new", icon="🔄")
        st.rerun()
    if c3.button("Retry broken", disabled=not len(broken) or config.DEMO, width="stretch"):
        jobs.refresh_all(list(broken["name"]))
        st.rerun()
    none = src[src["ats"].fillna("") == ""]["name"].tolist()
    if none:
        st.info(f"**No job board set for {len(none)} companies:** {', '.join(none[:15])}"
                + (f" and {len(none) - 15} more" if len(none) > 15 else "") + ".")
        if st.button(f"🔎 Find job boards for these {len(none)} companies", disabled=config.DEMO,
                     help="Tries each company's careers link, then its name on every supported job board. "
                          "About 2-5 seconds per company."):
            bar = st.progress(0.0, "Starting…")
            res = cmp.find_boards(on_progress=lambda p, n: bar.progress(p, f"Looking for {n}…"))
            bar.empty()
            st.toast(f"Found {res['found']} of {res['checked']}", icon="🔎")
            st.rerun()
        st.caption("Not found? Big companies often use Workday or their own site. Paste their careers link "
                   "(e.g. https://acme.wd3.myworkdayjobs.com/Careers) in the Companies table: Workday links are "
                   "recognised. Companies on their own site can't be fetched yet.")
    with st.expander("Which career sites work?"):
        st.markdown("Jobs are read from the public feed of these applicant-tracking systems (the same data their "
                    "careers pages show). The **slug** is the company's id in the link:\n\n"
                    "| ATS | Careers link looks like | Slug |\n|---|---|---|\n"
                    "| Greenhouse | boards.greenhouse.io/**acme** | acme |\n| Lever | jobs.lever.co/**acme** | acme |\n"
                    "| Ashby | jobs.ashbyhq.com/**acme** | acme |\n| SmartRecruiters | jobs.smartrecruiters.com/**Acme** | Acme |\n"
                    "| Recruitee | **acme**.recruitee.com | acme |\n| Workable | apply.workable.com/**acme** | acme |\n"
                    "| Personio | **acme**.jobs.personio.de | acme |\n"
                    "| Workday | **acme.wd3**.myworkdayjobs.com/**Careers** | acme.wd3/Careers |\n\n"
                    "Company on another system (Taleo, SuccessFactors, its own site…)? Add a fetcher in `copilot/fetchers.py`: "
                    "one function that returns a list of jobs.")

# ════════════════════════════════════════════════════════════════════════════ search & scoring
with tab_q:
    st.caption("What counts as a match and how jobs are scored. Saving rescores every job straight away.")
    lst = lambda key: ", ".join(jc.get(key) or [])
    split = lambda s: [x.strip() for x in s.replace("\n", ",").split(",") if x.strip()]
    with st.form("search"):
        c1, c2 = st.columns(2)
        inc = c1.text_area("Title must contain one of", lst("include_titles"), help="Comma-separated")
        exc = c2.text_area("…and none of", lst("exclude_titles"))
        c1, c2, c3 = st.columns([3, 1, 1])
        locs = c1.text_input("Locations", lst("locations"), help="A job matches if its location contains one of these")
        remote = c2.toggle("Remote counts", bool(jc.get("remote_ok", True)))
        min_s = c3.number_input("Dashboard min score", 0, 100, int(jc.get("min_score_to_show", 50)))
        st.markdown("**Scoring**")
        sc = jc["scoring"]
        kw = pd.DataFrame({"phrase": list(sc["title_keywords"]), "fit": list(sc["title_keywords"].values())})
        c1, c2 = st.columns([3, 2], gap="large")
        with c1:
            st.caption("Title phrases and how well they fit you (0 = not at all, 1 = perfect). The best one in the title counts.")
            kw = st.data_editor(kw, num_rows="dynamic", hide_index=True, width="stretch", column_config={
                "phrase": "Phrase in the title", "fit": st.column_config.NumberColumn("Fit", min_value=0.0, max_value=1.0, step=0.1)})
            langs = st.text_input("Languages you work in", ", ".join(sc.get("languages") or []),
                                  help="Ads asking for another language (e.g. 'fluent German') lose the penalty below")
            pen = st.slider("Language penalty (points)", 0, 60, int(sc.get("language_penalty", 30)))
        with c2:
            st.caption("How much each part weighs (rescaled to 100).")
            w = {k: st.slider(k.replace("_", " ").capitalize(), 0, 50, int(v)) for k, v in sc["weights"].items()}
            pref = st.text_input("Seniority words you like", ", ".join(sc["seniority"].get("prefer") or []))
            avoid = st.text_input("Seniority words to avoid", ", ".join(sc["seniority"].get("avoid") or []))
        if st.form_submit_button("Save and rescore", type="primary"):
            new = dict(jc)
            new.update(include_titles=split(inc), exclude_titles=split(exc), locations=split(locs), remote_ok=remote,
                       min_score_to_show=int(min_s))
            new["scoring"] = {**sc, "weights": w, "languages": split(langs), "language_penalty": pen,
                              "title_keywords": {r.phrase.strip().lower(): float(r.fit) for r in kw.dropna().itertuples() if str(r.phrase).strip()},
                              "seniority": {"prefer": split(pref), "avoid": split(avoid)}}
            config.set_value("jobs", new)
            n = jobs.rescore()
            st.toast(f"Saved. {n} jobs rescored.", icon="✅")
            st.rerun()
