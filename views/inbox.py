import pandas as pd
import streamlit as st

import ui
from copilot import config, db, inbox

ui.header("📬 Inbox", "Reads your job-search emails, sorts them with your rules, and suggests what to update. "
          "Nothing changes until you press Apply.")

status = inbox.gmail_status()
c1, c2 = st.columns([3, 2], gap="large")
with c1:
    if config.DEMO:
        st.info("These are **sample emails**. In the [downloadable version]({}) the page reads your Gmail "
                "(read-only) and sorts real emails the same way. Press **Apply** to see what each suggestion "
                "changes in the tracker.".format(config.REPO_URL), icon="📭")
    elif status == "connected":
        st.success("Gmail connected (read-only).", icon="✅")
        b1, b2 = st.columns(2)
        if b1.button("📥 Check Gmail now", type="primary", width="stretch"):
            with st.spinner("Reading Gmail…"):
                try:
                    n = inbox.ingest(inbox.gmail_fetch())
                    st.toast(f"{n} new emails sorted", icon="📬")
                except Exception as e:   # expired token, no internet…
                    st.error(f"Couldn't read Gmail: {e}")
            st.rerun()
        if b2.button("Disconnect", width="stretch"):
            inbox.gmail_disconnect()
            st.rerun()
        st.caption(f"Search used: `{config.get('inbox.gmail_query')}` (change it in ⚙️ Settings → Inbox rules)")
    elif status == "ready":
        st.info("Gmail credentials found. Sign in once to connect.", icon="🔑")
        if st.button("Connect Gmail", type="primary"):
            with st.spinner("A Google sign-in tab opened in your browser…"):
                inbox.gmail_fetch(limit=1)
            st.rerun()
    else:
        st.info("**Gmail isn't connected.** Set it up once (about 5 minutes, steps on the right), or try the page "
                "with sample emails.", icon="📭")
        if st.button("Load sample emails"):
            inbox.ingest(inbox.demo_messages())
            st.rerun()
with c2:
    with st.expander("How to connect Gmail", expanded=status == "missing" and not config.DEMO):
        st.markdown(
            "1. Go to [Google Cloud console](https://console.cloud.google.com/) → create a project.\n"
            "2. *APIs & Services → Library* → enable **Gmail API**.\n"
            "3. *OAuth consent screen* → External → add your own address as a **test user**.\n"
            "4. *Credentials → Create credentials → OAuth client ID* → type **Desktop app** → download the JSON.\n"
            "5. Save it as `config/gmail_credentials.json` and come back here.\n\n"
            "Access is **read-only**, and both files stay on your computer (they're git-ignored). "
            "Using Outlook or another mailbox? Add a reader in `copilot/inbox.py`: it only has to return "
            "a list of {sender, subject, snippet, received}.")

todo = db.query("SELECT * FROM inbox WHERE state = 'to review' ORDER BY received DESC")
st.subheader(f"To review ({len(todo)})")
if todo.empty:
    st.caption("All caught up.")
for r in todo.itertuples():
    with st.container(border=True):
        a, b, c = st.columns([5, 4, 2])
        a.markdown(f"**{r.subject}**  \n<small>{r.sender} · {str(r.received)[:16]}</small>", unsafe_allow_html=True)
        a.caption(str(r.snippet)[:220])
        b.markdown(f":blue-badge[{r.category}]")
        b.markdown(f"➡️ {r.detail}")
        if c.button("Apply", key=f"ap_{r.id}", type="primary", width="stretch"):
            inbox.apply(int(r.id))
            st.toast("Done", icon="✅")
            st.rerun()
        if c.button("Ignore", key=f"ig_{r.id}", width="stretch"):
            db.update("inbox", int(r.id), {"state": "ignored"})
            st.rerun()

with st.expander("History (applied, logged and ignored emails)"):
    hist = db.query("SELECT received, category, company, subject, detail, state FROM inbox WHERE state != 'to review' "
                    "ORDER BY received DESC")
    st.dataframe(hist, hide_index=True, width="stretch")

with st.expander("Your sorting rules"):
    rules = pd.DataFrame([{"Rule": r["name"], "From contains": ", ".join(r.get("senders") or []),
                           "Text contains": ", ".join(r.get("words") or []), "Action": r.get("action"),
                           "To-do / status": r.get("todo") or r.get("set_status") or ""}
                          for r in config.get("inbox.rules", [])])
    st.dataframe(rules, hide_index=True, width="stretch")
    st.caption("Checked top to bottom; the first match wins. Edit them in ⚙️ Settings → Inbox rules. "
               "E.g. switch 'Assessment / personality test' to *skip* if you don't do those.")
