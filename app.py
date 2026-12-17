"""Job Hunt Copilot: run with `streamlit run app.py`."""
import streamlit as st

from copilot import config, db, demo

st.set_page_config(page_title=config.get("app.name", "Job Hunt Copilot"), page_icon=config.get("app.icon", "🧭"),
                   layout="wide")

first_run = not config.DB_FILE.exists()
db.init()
if first_run:                       # brand-new install: show the app with demo data
    demo.load()

pages = {
    "": [st.Page("views/dashboard.py", title="Dashboard", icon="🏠", default=True)],
    "Pipeline": [st.Page("views/applications.py", title="Applications", icon="📨"),
                 st.Page("views/jobs.py", title="Jobs", icon="💼")],
    "Network": [st.Page("views/companies.py", title="Companies & contacts", icon="🏢"),
                st.Page("views/inbox.py", title="Inbox", icon="📬")],
    "Setup": [st.Page("views/settings.py", title="Settings", icon="⚙️")],
}
st.navigation(pages).run()
