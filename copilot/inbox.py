"""Read job-search emails, sort them with the rules in settings (inbox.rules), and suggest what to update.

Nothing changes in your tracker until you press "Apply" on a suggestion. Gmail access is read-only.

Gmail setup (once, ~5 minutes) is explained on the Inbox page. Files it uses (both git-ignored):
    config/gmail_credentials.json   OAuth client you download from Google Cloud
    config/gmail_token.json         created after you sign in once
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from email.utils import parseaddr

import pandas as pd

from . import config, db

CREDENTIALS = config.CONFIG_DIR / "gmail_credentials.json"
TOKEN = config.CONFIG_DIR / "gmail_token.json"
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


# ── classification (pure functions, tested) ─────────────────────────────────
def _contains(text: str, words) -> str | None:
    t = (text or "").lower()
    return next((w for w in words or [] if str(w).lower() in t), None)


def classify(sender: str, subject: str, snippet: str, rules: list[dict] | None = None) -> dict | None:
    """First rule whose senders and/or words match. A rule with both needs either one to match."""
    rules = rules if rules is not None else config.get("inbox.rules", [])
    body = f"{subject}\n{snippet}"
    for r in rules:
        if (r.get("senders") and _contains(sender, r["senders"])) or (r.get("words") and _contains(body, r["words"])):
            return r
    return None


def _domain(s: str) -> str:
    addr = parseaddr(s or "")[1] or s or ""
    d = addr.split("@")[-1].lower()
    return ".".join(d.split(".")[-2:]) if d.count(".") >= 1 else d


def match_company(sender: str, subject: str, snippet: str, companies: pd.DataFrame) -> str | None:
    """Company whose website domain is the sender's, or whose name appears in the email."""
    dom = _domain(sender)
    for c in companies.itertuples():
        site = re.sub(r"^https?://(www\.)?", "", str(c.website or "")).split("/")[0].lower()
        if site and dom and (dom == site or dom.endswith("." + site) or site.endswith(dom)):
            return c.name
    hay = f"{parseaddr(sender or '')[0]} {subject} {snippet}".lower()
    for c in sorted(companies.itertuples(), key=lambda c: -len(str(c.name))):   # longest name first
        if len(str(c.name)) >= 3 and re.search(rf"(?<![a-z]){re.escape(str(c.name).lower())}(?![a-z])", hay):
            return c.name
    return None


def suggestion(rule: dict | None, company: str | None, app: dict | None) -> tuple[str, str]:
    """(action, human-readable detail)"""
    if not rule:
        return "none", "No rule matched. Add one in Settings if this kind of email matters"
    a = rule.get("action", "log")
    who = f" · {company}" if company else ""
    if a == "skip":
        return a, "Ignored by rule"
    if a == "status":
        return a, f"Set status → {rule.get('set_status', 'Rejected')}{who}" + ("" if app else " (no application found)")
    if a == "advance":
        st = config.stages()
        cur = (app or {}).get("stage") or st[0]
        nxt = st[min(st.index(cur) + 1, len(st) - 1)] if cur in st else cur
        return a, f"Move to '{nxt}' + to-do: {rule.get('todo', 'Follow up')}{who}" + ("" if app else " (no application found)")
    if a == "todo":
        return a, f"To-do: {rule.get('todo', rule['name'])}{who}"
    return "log", f"Just logged{who}"


# ── storing and applying ────────────────────────────────────────────────────
def latest_application(company: str | None) -> dict | None:
    if not company:
        return None
    a = db.query("SELECT * FROM applications WHERE company = ? ORDER BY (status = 'Active') DESC, last_update DESC, applied_on DESC LIMIT 1",
                 [company])
    return None if a.empty else a.iloc[0].to_dict()


def ingest(messages: list[dict]) -> int:
    """Classify and store new messages (dicts with msg_id, received, sender, subject, snippet). Returns how many were new."""
    rules = config.get("inbox.rules", [])
    companies = db.query("SELECT name, website FROM companies")
    known = set(db.query("SELECT msg_id FROM inbox")["msg_id"])
    n = 0
    for m in messages:
        if m["msg_id"] in known:
            continue
        rule = classify(m["sender"], m["subject"], m["snippet"], rules)
        company = match_company(m["sender"], m["subject"], m["snippet"], companies)
        app = latest_application(company)
        action, detail = suggestion(rule, company, app)
        db.insert("inbox", {**m, "category": rule["name"] if rule else "Other", "action": action, "detail": detail,
                            "company": company, "application_id": app["id"] if app else None,
                            "state": {"skip": "ignored", "none": "ignored", "log": "done"}.get(action, "to review")})
        n += 1
    return n


def apply(inbox_id: int) -> str:
    row = db.query("SELECT * FROM inbox WHERE id = ?", [inbox_id]).iloc[0]
    rule = next((r for r in config.get("inbox.rules", []) if r["name"] == row["category"]), {})
    when = str(row["received"])[:10]
    app = None
    if pd.notna(row["application_id"]):
        a = db.query("SELECT * FROM applications WHERE id = ?", [int(row["application_id"])])
        app = None if a.empty else a.iloc[0].to_dict()
    action = row["action"]
    if action in ("status", "advance") and app:
        ch = {"last_update": when}
        if not app.get("first_response"):
            ch["first_response"] = when
        if action == "status":
            ch["status"] = rule.get("set_status", "Rejected")
        else:
            st = config.stages()
            cur = app.get("stage") or st[0]
            ch["stage"] = st[min(st.index(cur) + 1, len(st) - 1)] if cur in st else cur
            ch["status"] = "Active"
        db.update("applications", app["id"], ch)
    if action in ("todo", "advance"):
        title = rule.get("todo", row["category"]) + (f": {row['company']}" if row["company"] else f" ({row['subject'][:60]})")
        db.insert("tasks", {"title": title, "due": date.today().isoformat(), "company": row["company"],
                            "application_id": app["id"] if app else None, "source": "inbox"})
    db.update("inbox", inbox_id, {"state": "done"})
    return row["detail"]


# ── Gmail ───────────────────────────────────────────────────────────────────
def gmail_status() -> str:
    """'connected' / 'ready' (credentials file present, not signed in yet) / 'missing' (no credentials file)"""
    if TOKEN.exists():
        return "connected"
    return "ready" if CREDENTIALS.exists() else "missing"


def _service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES) if TOKEN.exists() else None
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS), SCOPES)
        creds = flow.run_local_server(port=0)     # opens a Google sign-in tab in your browser
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def gmail_fetch(query: str | None = None, limit: int = 200) -> list[dict]:
    svc = _service()
    query = query or config.get("inbox.gmail_query", "newer_than:30d")
    ids, token = [], None
    while len(ids) < limit:
        res = svc.users().messages().list(userId="me", q=query, pageToken=token, maxResults=100).execute()
        ids += [m["id"] for m in res.get("messages", [])]
        token = res.get("nextPageToken")
        if not token:
            break
    out = []
    for mid in ids[:limit]:
        m = svc.users().messages().get(userId="me", id=mid, format="metadata",
                                       metadataHeaders=["From", "Subject"]).execute()
        h = {x["name"]: x["value"] for x in m["payload"].get("headers", [])}
        out.append({"msg_id": mid, "sender": h.get("From", ""), "subject": h.get("Subject", ""),
                    "snippet": m.get("snippet", ""),
                    "received": datetime.fromtimestamp(int(m["internalDate"]) / 1000).strftime("%Y-%m-%d %H:%M")})
    return out


def gmail_disconnect() -> None:
    if TOKEN.exists():
        TOKEN.unlink()


def demo_messages(today: date | None = None) -> list[dict]:
    """A few made-up emails so the Inbox page can be tried without connecting anything."""
    t = today or date.today()
    d = lambda n, h="09:30": f"{(t - timedelta(days=n)).isoformat()} {h}"
    raw = [
        ("Talent team <careers@northwindpay.example>", "Your application for Account Executive", "Thank you for applying to Northwind Pay. We have received your application and will review it shortly.", 0),
        ("Laura Méndez <laura@vaultline.example>", "Interview: Partner Manager at Vaultline", "Hi! Thanks for your application. We'd love to invite you to a first interview. Could you share your availability for next week?", 0),
        ("Recruiting <no-reply@cobaltledger.example>", "Update on your application", "Unfortunately, we have decided not to proceed with your application at this time.", 1),
        ("SHL Assessments <noreply@shl.com>", "Kestrel Cyber: complete your online assessment", "As part of your application to Kestrel Cyber, please complete the personality questionnaire within 5 days.", 1),
        ("LinkedIn <messages-noreply@linkedin.com>", "Marta sent you a message", "Hi, I'm recruiting for a Customer Success role in Madrid. Are you open to a chat?", 2),
        ("LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", "30 new jobs for 'business development' in Madrid", "Account Executive at …", 2),
        ("People team <jobs@tessellate.example>", "Next steps: case study", "Congratulations on moving forward! The next step is a short case study. Please book a time with the hiring manager.", 3),
        ("Brightpath Analytics <hr@brightpath.example>", "Business Analyst position", "We regret to inform you that the position has been filled.", 4),
        ("Javier Ortiz <javier@headhunt.example>", "A role that might interest you", "I came across your profile and have an opportunity in fintech partnerships.", 5),
        ("Ember Analytics <careers@emberanalytics.example>", "Thanks for applying!", "Thank you for your application to Ember Analytics.", 6),
    ]
    return [{"msg_id": f"demo-{i}", "sender": s, "subject": sub, "snippet": snip, "received": d(n)}
            for i, (s, sub, snip, n) in enumerate(raw)]
