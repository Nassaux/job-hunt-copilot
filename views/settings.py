import io
import re

import pandas as pd
import streamlit as st
import yaml

import ui
from copilot import config, db, demo

ui.header("⚙️ Settings", "Everything here is saved to config/settings.yaml, a plain file you can also edit by hand. "
          "Job search and scoring live on the 💼 Jobs page.")
cfg = config.load()
split = lambda s: [x.strip() for x in str(s or "").replace("\n", ",").split(",") if x.strip()]
saved = lambda: (st.toast("Saved", icon="✅"), st.rerun())

t1, t2, t3, t4, t5 = st.tabs(["🪜 Pipeline", "🧱 Columns", "📊 Analytics", "📬 Inbox rules", "💾 Data"])

# ════════════════════════════════════════════════════════════════════════════ pipeline
with t1:
    with st.form("pipeline"):
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("App name", cfg["app"]["name"])
        owner = c2.text_input("Your first name", cfg["app"].get("owner") or "")
        goal = c3.number_input("Weekly goal (applications)", 0, 100, int(cfg["app"].get("weekly_goal") or 0))
        st.markdown("**Stages of a hiring process**, in order. The first is 'sent', the last is the offer.")
        c1, c2 = st.columns([2, 3], gap="large")
        with c1:
            stages = st.data_editor(pd.DataFrame({"Stage": cfg["pipeline"]["stages"]}), num_rows="dynamic",
                                    hide_index=True, width="stretch", key="stages_ed")
            st.caption("To reorder: edit the names in place. Applications keep their stage text; if you rename a "
                       "stage, update them in the tracker (filter by stage).")
        with c2:
            st_list = [s for s in stages["Stage"].dropna().map(str).map(str.strip) if s]
            inter = st.selectbox("First stage that counts as an interview", st_list,
                                 index=st_list.index(cfg["pipeline"]["interview_from"]) if cfg["pipeline"]["interview_from"] in st_list else min(1, len(st_list) - 1))
            statuses = st.text_input("Statuses (comma-separated, keep 'Active' first)", ", ".join(cfg["pipeline"]["statuses"]))
            ghost = st.number_input("Count as ghosted after … days without news", 5, 120, int(cfg["pipeline"]["ghost_after_days"]))
            fu = st.number_input("Suggest a follow-up after … days", 1, 60, int(cfg["pipeline"]["follow_up_after_days"]))
        if st.form_submit_button("Save", type="primary"):
            cfg["app"].update(name=name, owner=owner, weekly_goal=int(goal))
            cfg["pipeline"].update(stages=st_list, interview_from=inter, statuses=split(statuses),
                                   ghost_after_days=int(ghost), follow_up_after_days=int(fu))
            config.save(cfg)
            saved()

# ════════════════════════════════════════════════════════════════════════════ columns
with t2:
    st.markdown("**Extra columns of the applications table.** Add a row to create a column. "
                "Tick *Compare* to be able to split the analytics by it (\"answer rate by …\").")
    TYPES = ["text", "choice", "number", "date", "yesno", "link"]
    fdf = pd.DataFrame([{"label": f["label"], "type": f.get("type", "text"), "options": ", ".join(f.get("options") or []),
                         "compare": bool(f.get("compare")), "key": f["key"]} for f in cfg["applications"]["fields"]])
    with st.form("fields"):
        ed = st.data_editor(fdf, num_rows="dynamic", hide_index=True, width="stretch", column_config={
            "label": st.column_config.TextColumn("Column name", required=True),
            "type": st.column_config.SelectboxColumn("Type", options=TYPES, required=True,
                                                     help="choice = dropdown (fill Options) · yesno = checkbox"),
            "options": st.column_config.TextColumn("Options (for choice)", width="large"),
            "compare": st.column_config.CheckboxColumn("Compare"),
            "key": st.column_config.TextColumn("Database name", disabled=True, help="Set automatically from the name")})
        st.caption("Removing a column only hides it: the data stays in the database, and comes back if you re-add it "
                   "with the same name.")
        if st.form_submit_button("Save columns", type="primary"):
            out, core = [], set(db.columns("applications")) - {f["key"] for f in cfg["applications"]["fields"]}
            for r in ed.dropna(subset=["label"]).itertuples():
                key = r.key if isinstance(r.key, str) and r.key else re.sub(r"[^a-z0-9]+", "_", r.label.lower()).strip("_")
                if key in core:
                    key += "_x"
                f = {"key": key, "label": r.label.strip(), "type": r.type or "text", "compare": bool(r.compare)}
                if f["type"] == "choice":
                    f["options"] = split(r.options)
                out.append(f)
            cfg["applications"]["fields"] = out
            config.save(cfg)
            db.init()                  # adds the new columns to the database
            saved()

# ════════════════════════════════════════════════════════════════════════════ analytics
with t3:
    an_cfg = cfg["analytics"]
    with st.form("analytics"):
        st.markdown("**When does an application count in the rates?**")
        st.caption("Counts (applications sent, per week) always use everything. Rates (answer rate, interview "
                   "rate…) only use applications old enough to have had an answer, otherwise a busy week makes "
                   "every rate look worse than it is.")
        auto = str(an_cfg.get("mature_after_days")).lower() == "auto"
        mode = st.radio("Mature after", ["Automatic", "Fixed number of days"], index=0 if auto else 1, horizontal=True)
        c1, c2, c3 = st.columns(3)
        q = c1.slider("Automatic: when this share of answers has arrived", 0.5, 0.95, float(an_cfg.get("mature_quantile", .8)), 0.05,
                      help="0.8 = the day by which 80% of your answers came in (kept between 7 and 30 days)")
        days = c2.number_input("Fixed: days", 1, 90, 14 if auto else int(an_cfg["mature_after_days"]))
        mn = c3.number_input("Groups smaller than this are shown pale", 1, 50, int(an_cfg.get("min_group_size", 5)))
        if st.form_submit_button("Save", type="primary"):
            cfg["analytics"] = {"mature_after_days": "auto" if mode == "Automatic" else int(days),
                                "mature_quantile": float(q), "min_group_size": int(mn)}
            config.save(cfg)
            saved()

# ════════════════════════════════════════════════════════════════════════════ inbox rules
with t4:
    st.caption("Checked top to bottom; the first rule that matches an email wins. A rule matches if the sender "
               "contains one of *From contains*, or the subject/first lines contain one of *Text contains*.")
    ACTIONS = ["todo", "status", "advance", "log", "skip"]
    rdf = pd.DataFrame([{"name": r["name"], "senders": ", ".join(r.get("senders") or []),
                         "words": ", ".join(r.get("words") or []), "action": r.get("action", "log"),
                         "todo": r.get("todo") or "", "set_status": r.get("set_status") or ""}
                        for r in cfg["inbox"]["rules"]])
    with st.form("rules"):
        qry = st.text_input("Gmail search (what to read)", cfg["inbox"]["gmail_query"],
                            help="Gmail search syntax, e.g. newer_than:30d -category:promotions")
        ed = st.data_editor(rdf, num_rows="dynamic", hide_index=True, width="stretch", column_config={
            "name": st.column_config.TextColumn("Rule", required=True),
            "senders": st.column_config.TextColumn("From contains", width="medium"),
            "words": st.column_config.TextColumn("Text contains", width="large"),
            "action": st.column_config.SelectboxColumn("Action", options=ACTIONS, required=True,
                                                       help="todo: add a to-do · status: set the application's status · "
                                                            "advance: move it one stage forward + to-do · log: just record it · skip: ignore"),
            "todo": "To-do text",
            "set_status": st.column_config.SelectboxColumn("Status to set", options=config.statuses())})
        st.caption("To change the order, move the text between rows. Example: set 'Assessment / personality test' to *skip*.")
        if st.form_submit_button("Save rules", type="primary"):
            rules = []
            for r in ed.dropna(subset=["name"]).itertuples():
                d = {"name": r.name, "action": r.action or "log"}
                if split(r.senders):
                    d["senders"] = split(r.senders)
                if split(r.words):
                    d["words"] = split(r.words)
                if isinstance(r.todo, str) and r.todo.strip():
                    d["todo"] = r.todo.strip()
                if isinstance(r.set_status, str) and r.set_status:
                    d["set_status"] = r.set_status
                rules.append(d)
            cfg["inbox"].update(gmail_query=qry, rules=rules)
            config.save(cfg)
            saved()

# ════════════════════════════════════════════════════════════════════════════ data
with t5:
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("**Export**")
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as xl:
            for t in ["applications", "companies", "contacts", "jobs", "tasks", "inbox"]:
                db.query(f"SELECT * FROM {t}").to_excel(xl, sheet_name=t, index=False)
        st.download_button("⬇️ Download everything (Excel)", buf.getvalue(), "job_hunt_copilot.xlsx", width="stretch")
        st.caption(f"The database itself is one file: `{config.DB_FILE.relative_to(config.ROOT) if config.DB_FILE.is_relative_to(config.ROOT) else config.DB_FILE}` "
                   "(SQLite: open it with any SQLite browser, or pandas).")
        st.markdown("**Start over**")
        sure = st.checkbox("I understand this deletes the data in the app")
        b1, b2 = st.columns(2)
        if b1.button("🧹 Start with an empty database", disabled=not sure, width="stretch"):
            db.wipe()
            st.toast("Empty. Add your first company or application.", icon="🧹")
            st.rerun()
        if b2.button("🧪 Reload demo data", disabled=not sure, width="stretch"):
            demo.load()
            st.rerun()
    with c2:
        st.markdown("**Settings file**")
        st.caption("Your changes compared with the defaults. Edit and save, or reset to defaults.")
        raw = config.USER_FILE.read_text(encoding="utf-8") if config.USER_FILE.exists() else "# nothing changed yet\n"
        txt = st.text_area("config/settings.yaml", raw, height=300, label_visibility="collapsed")
        b1, b2 = st.columns(2)
        if b1.button("Save file", width="stretch"):
            try:
                config.save(config._merge(config.defaults(), yaml.safe_load(txt) or {}))
                db.init()
                saved()
            except yaml.YAMLError as e:
                st.error(f"Not valid YAML: {e}")
        if b2.button("Reset to defaults", width="stretch"):
            config.reset()
            saved()
        with st.expander("See all defaults (config/default.yaml)"):
            st.code(config.DEFAULT_FILE.read_text(encoding="utf-8"), language="yaml")
