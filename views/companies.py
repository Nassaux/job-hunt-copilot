import pandas as pd
import streamlit as st

import ui
from copilot import companies as cmp
from copilot import config, db, enrich, fetchers, jobs

ui.header("🏢 Companies & contacts", "Your database. Edit cells directly; everything saves by itself.")
SIZES = ["1-10", "11-50", "51-200", "201-1000", "1001-5000", "5000+"]
KINDS = ["Recruiter", "Hiring manager", "Referral", "Peer", "Other"]

tab_c, tab_p, tab_one = st.tabs(["🏢 Companies", "👥 Contacts", "🔍 Company file"])

# ════════════════════════════════════════════════════════════════════════════ companies
with tab_c:
    c1, c2, c3 = st.columns([4, 2, 2])
    q = c1.text_input("Search companies", placeholder="name, sector, city…", label_visibility="collapsed")
    with c3.popover("📥 Import companies", width="stretch"):
        st.markdown("**Starter list:** the 100 largest listed tech companies in Europe (ASML, SAP, Spotify, "
                    "Adyen, Amadeus…). Then go to 💼 Jobs → Sources → *Find job boards* to fetch their jobs.")
        if st.button("Add the 100 companies", type="primary", width="stretch"):
            added, skipped = cmp.import_starter()
            st.toast(f"{added} companies added" + (f", {skipped} already there" if skipped else ""), icon="📥")
            st.rerun()
        st.divider()
        st.markdown("**Your own list** (CSV or Excel). Columns used: name (required), sector, size, hq, priority, "
                    "website, careers_url, notes.")
        up = st.file_uploader("File", type=["csv", "xlsx"], label_visibility="collapsed", key="comp_up")
        if up and st.button("Import file", width="stretch"):
            try:
                added, skipped = cmp.import_companies(pd.read_csv(up) if up.name.endswith(".csv") else pd.read_excel(up))
                st.toast(f"{added} companies added, {skipped} skipped", icon="📥")
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    with c2.popover("➕ Add a company", width="stretch"):
        with st.form("add_company", clear_on_submit=True, border=False):
            name = st.text_input("Name *")
            website = st.text_input("Website", placeholder="acme.com")
            careers = st.text_input("Careers page link", placeholder="https://jobs.lever.co/acme",
                                    help="If it's hosted on Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, "
                                         "Workable or Personio, jobs will be fetched automatically.")
            sector = st.text_input("Sector")
            prio = st.radio("Priority", [1, 2, 3], index=1, horizontal=True, help="1 = dream company, 3 = maybe")
            look = st.checkbox("Look it up now (description + job board)", value=not config.DEMO, disabled=config.DEMO,
                               help="Reads the website's description and tries to find the job board. Needs internet.")
            if st.form_submit_button("Add", type="primary") and name.strip():
                row = {"name": name.strip(), "website": website and (website if website.startswith("http") else f"https://{website}"),
                       "careers_url": careers, "sector": sector, "priority": prio}
                hit = fetchers.detect(careers) if careers else None
                if config.DEMO:
                    hit = None
                if look:
                    with st.spinner("Looking it up…"):
                        row["description"] = enrich.description(row["website"])
                        if not hit:
                            found = fetchers.probe(name)
                            hit = found[0][:2] if found else None
                if hit:
                    row["ats"], row["ats_slug"] = hit
                if db.scalar("SELECT 1 FROM companies WHERE name = ?", [row["name"]]):
                    st.error("That company is already in your list.")
                else:
                    db.insert("companies", row)
                    if hit:
                        res = jobs.refresh_company(row["name"], *hit)
                        jobs.rescore()
                        st.toast(f"Job board found ({hit[0]}): {res['open']} open jobs", icon="💼")
                    else:
                        st.toast("Added. No job board found: set ATS + slug in the table if you know them.", icon="ℹ️")
                    st.rerun()

    comp = db.query("""SELECT c.*, (SELECT COUNT(*) FROM applications a WHERE a.company = c.name) AS apps,
                              (SELECT COUNT(*) FROM jobs j WHERE j.company = c.name AND j.closed_on IS NULL
                                                             AND j.in_scope = 1) AS matches
                       FROM companies c ORDER BY priority IS NULL, priority, name""")
    comp["board"] = comp["fetch_status"].map(lambda s: ui.STATUS_ICON.get(s if isinstance(s, str) else None))
    if q:
        comp = comp[comp.astype(str).agg(" ".join, axis=1).str.lower().str.contains(q.lower(), regex=False)]
    comp[["sector", "hq", "notes", "ats_slug"]] = comp[["sector", "hq", "notes", "ats_slug"]].fillna("")
    old_names = dict(zip(comp["id"], comp["name"]))

    def company_saved(ch, old):
        if old is not None and "name" in ch and ch["name"] and ch["name"] != old["name"]:
            db.rename_company(old["name"], ch["name"])
        if "careers_url" in ch and ch["careers_url"] and "ats" not in ch:
            hit = fetchers.detect(ch["careers_url"])
            if hit:
                ch["ats"], ch["ats_slug"] = hit
        return ch

    ui.editable_table(comp, "companies", "companies", required="name", transform=company_saved, height=520,
                      column_order=["name", "priority", "sector", "size", "hq", "apps", "matches", "board", "ats",
                                    "ats_slug", "website", "careers_url", "notes"],
                      column_config={
                          "name": st.column_config.TextColumn("Company", required=True, pinned=True),
                          "priority": st.column_config.SelectboxColumn("Priority", options=[1, 2, 3], width="small",
                                                                       help="1 = dream company … 3 = maybe. Feeds the job score."),
                          "sector": "Sector", "hq": "HQ",
                          "size": st.column_config.SelectboxColumn("Size", options=SIZES),
                          "apps": st.column_config.NumberColumn("Apps", disabled=True, width="small"),
                          "matches": st.column_config.NumberColumn("Open matches", disabled=True, width="small"),
                          "board": st.column_config.TextColumn("Job board", disabled=True,
                                                               help="Health of the last fetch. Details on the Jobs page → Sources."),
                          "ats": st.column_config.SelectboxColumn("ATS", options=list(fetchers.FETCHERS)),
                          "ats_slug": st.column_config.TextColumn("Slug", help="The company's id on its ATS, e.g. 'acme' in jobs.lever.co/acme"),
                          "website": st.column_config.LinkColumn("Website"),
                          "careers_url": st.column_config.LinkColumn("Careers page", help="Paste the link: the ATS and slug are detected"),
                          "notes": st.column_config.TextColumn("Notes", width="large")})
    st.caption("Tip: paste a careers link (e.g. https://boards.greenhouse.io/acme) and the ATS + slug fill themselves.")

# ════════════════════════════════════════════════════════════════════════════ contacts
with tab_p:
    names = db.query("SELECT name FROM companies ORDER BY name")["name"].tolist()
    ppl = db.query("SELECT * FROM contacts ORDER BY company, name")
    ppl = ui.to_dates(ppl, ["last_contact", "next_follow_up"])
    for c in ["title", "email", "linkedin_url", "notes"]:
        ppl[c] = ppl[c].fillna("")
    ui.editable_table(ppl, "contacts", "contacts", required="name", height=480,
                      column_order=["name", "company", "title", "kind", "email", "linkedin_url", "last_contact",
                                    "next_follow_up", "notes"],
                      column_config={
                          "name": st.column_config.TextColumn("Name", required=True, pinned=True),
                          "company": st.column_config.SelectboxColumn("Company", options=names),
                          "title": "Job title",
                          "kind": st.column_config.SelectboxColumn("Who", options=KINDS),
                          "email": "Email",
                          "linkedin_url": st.column_config.LinkColumn("LinkedIn", display_text="profile"),
                          "last_contact": st.column_config.DateColumn("Last contact", format="DD MMM YY"),
                          "next_follow_up": st.column_config.DateColumn("Follow up on", format="DD MMM YY",
                                                                        help="Shows up in Today's focus on the day"),
                          "notes": st.column_config.TextColumn("Notes", width="large")})

    st.markdown("##### 🔎 Find people to contact")
    c1, c2, c3 = st.columns([2, 3, 1])
    who_c = c1.selectbox("Company", names, index=None, placeholder="Company", label_visibility="collapsed")
    who_r = c2.text_input("Roles", "recruiter OR talent acquisition OR head of sales", label_visibility="collapsed")
    if who_c:
        l = enrich.links(who_c, roles=who_r)
        c3.link_button("Search LinkedIn", l["People at the company (LinkedIn)"], width="stretch")
        st.caption(f"[Same search through Google]({l['Same search via Google']}) (often finds more profiles). "
                   "Add the people you find to the table above.")

# ════════════════════════════════════════════════════════════════════════════ one company
with tab_one:
    names = db.query("SELECT name FROM companies ORDER BY name")["name"].tolist()
    pick = st.selectbox("Company", names, index=None, placeholder="Pick a company to see everything about it")
    if pick:
        c = db.query("SELECT * FROM companies WHERE name = ?", [pick]).iloc[0]
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.subheader(pick)
            meta = " · ".join(str(x) for x in [c["sector"], c["size"], c["hq"],
                                               f"priority {int(c['priority'])}" if pd.notna(c["priority"]) else None]
                              if x is not None and str(x) not in ("", "nan", "None"))
            st.caption(meta)
            st.write(c["description"] if isinstance(c["description"], str) and c["description"] else
                     "_No description yet._")
            b1, b2 = st.columns(2)
            if b1.button("📝 Get description from website", disabled=not c["website"] or config.DEMO, width="stretch"):
                d = enrich.description(c["website"])
                if d:
                    db.update("companies", int(c["id"]), {"description": d})
                    st.rerun()
                st.warning("The website didn't give a description (or couldn't be reached).")
            if b2.button("💼 Find & refresh job board", width="stretch", disabled=config.DEMO):
                hit = (c["ats"], c["ats_slug"]) if c["ats"] and c["ats_slug"] else fetchers.detect(c["careers_url"] or "")
                if not hit:
                    with st.spinner("Trying the usual job boards…"):
                        found = fetchers.probe(pick)
                    hit = found[0][:2] if found else None
                if hit:
                    db.update("companies", int(c["id"]), {"ats": hit[0], "ats_slug": hit[1]})
                    r = jobs.refresh_company(pick, *hit)
                    jobs.rescore()
                    st.toast(f"{r['status']}: {r['open']} open jobs, {r['new']} new", icon="💼")
                    st.rerun()
                st.warning("No job board found. If you know where they post jobs, paste the link in 'Careers page'.")
            ui.offline_note("Looking companies up")
            st.markdown("**Applications**")
            ap = db.query("SELECT role, applied_on, stage, status, next_step FROM applications WHERE company = ? "
                          "ORDER BY applied_on DESC", [pick])
            if len(ap):
                st.dataframe(ap, hide_index=True, width="stretch")
            else:
                st.caption("None yet.")
            st.markdown("**Open matching jobs**")
            jb = db.query("SELECT score, title, location, url FROM jobs WHERE company = ? AND closed_on IS NULL "
                          "AND in_scope = 1 ORDER BY score DESC", [pick])
            if len(jb):
                st.dataframe(jb, hide_index=True, width="stretch", column_config={
                    "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d"),
                    "url": st.column_config.LinkColumn("Link", display_text="open")})
            else:
                st.caption("None right now.")
        with right:
            st.markdown("**Links**")
            if c["website"]:
                st.markdown(f"🌐 [Website]({c['website']})")
            if c["careers_url"]:
                st.markdown(f"💼 [Careers page]({c['careers_url']})")
            for label, url in enrich.links(pick, c["website"]).items():
                st.markdown(f"↗ [{label}]({url})")
            st.markdown("**Contacts**")
            pc = db.query("SELECT name, title, kind, email FROM contacts WHERE company = ?", [pick])
            if len(pc):
                st.dataframe(pc, hide_index=True, width="stretch")
            else:
                st.caption("None yet.")
