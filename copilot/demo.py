"""Demo data: fictional companies (.example domains), fictional people, made-up outcomes.

Generated relative to today, so the demo always looks like a job search in progress.
Clear it from the Settings page ("Start with an empty database") when you begin your own.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

from . import config, db, inbox, jobs

COMPANIES = [
    # name, sector, size, hq, priority, domain, ats, slug, fetch_status
    ("Northwind Pay", "Fintech", "201-1000", "Madrid", 1, "northwindpay", "greenhouse", "northwindpay", "ok"),
    ("Vaultline Security", "Cybersecurity", "1001-5000", "Barcelona", 1, "vaultline", "lever", "vaultline", "ok"),
    ("Cobalt Ledger", "Fintech", "51-200", "Madrid", 2, "cobaltledger", "ashby", "cobaltledger", "ok"),
    ("Kestrel Cyber", "Cybersecurity", "5000+", "Dublin", 1, "kestrelcyber", "smartrecruiters", "KestrelCyber", "ok"),
    ("Tessellate Data", "SaaS", "201-1000", "Madrid", 1, "tessellate", "greenhouse", "tessellate", "ok"),
    ("Brightpath Analytics", "SaaS", "51-200", "Barcelona", 2, "brightpath", "workable", "brightpath", "ok"),
    ("Ember Analytics", "SaaS", "201-1000", "Lisbon", 2, "emberanalytics", "recruitee", "ember", "ok"),
    ("Lumen Bank", "Banking", "5000+", "Madrid", 2, "lumenbank", "personio", "lumenbank", "broken"),
    ("Orbis Commerce", "E-commerce", "1001-5000", "Barcelona", 3, "orbiscommerce", "lever", "orbis", "ok"),
    ("Pinecrest Software", "SaaS", "201-1000", "Remote", 2, "pinecrest", "ashby", "pinecrest", "empty"),
    ("Solstice Payments", "Fintech", "201-1000", "Paris", 1, "solsticepay", "greenhouse", "solsticepayments", "ok"),
    ("Atlas Trade", "Fintech", "51-200", "Madrid", 1, "atlastrade", "greenhouse", "atlas-trade", "broken"),
    ("Nimbus HR", "SaaS", "51-200", "Barcelona", 3, "nimbushr", None, None, None),
    ("Riverstone Insurance", "Insurtech", "1001-5000", "Madrid", 3, "riverstone", None, None, None),
    ("Helix Logistics", "Logistics", "201-1000", "Barcelona", 3, "helixlogistics", "workable", "helix", "ok"),
    ("Marigold Capital", "Wealthtech", "51-200", "Madrid", 2, "marigoldcap", None, None, None),
    ("Granite Systems", "Cybersecurity", "1001-5000", "Amsterdam", 2, "granitesystems", "smartrecruiters", "GraniteSystems", "ok"),
    ("Polaris Exchange", "Crypto", "201-1000", "Remote", 1, "polarisx", "ashby", "polaris", "ok"),
    ("Saffron Retail", "E-commerce", "5000+", "Madrid", 3, "saffronretail", None, None, None),
    ("Quill Legal Tech", "SaaS", "11-50", "Barcelona", 3, "quill", None, None, None),
    ("Ferrovia Cloud", "Cloud", "1001-5000", "Madrid", 2, "ferrovia", "greenhouse", "ferrovia", "ok"),
    ("Halden Consulting", "Consulting", "5000+", "Madrid", 3, "halden", None, None, None),
]
BLURB = {"Fintech": "Payments and banking software for European businesses.",
         "Cybersecurity": "Security platform protecting enterprise networks and cloud workloads.",
         "SaaS": "B2B software company selling subscriptions to mid-market and enterprise customers.",
         "Banking": "Retail and business bank with a growing digital arm.",
         "E-commerce": "Online marketplace and retail technology.",
         "Insurtech": "Digital insurance products for small businesses.",
         "Logistics": "Software for freight and last-mile delivery.",
         "Wealthtech": "Investment and savings app for retail investors.",
         "Crypto": "Digital-asset exchange and custody for institutions.",
         "Cloud": "Cloud infrastructure and hosting provider.",
         "Consulting": "Technology and strategy consulting firm."}
ROLES = {
    "Sales": ["Account Executive", "Senior Account Executive", "Mid-Market Account Executive"],
    "Business development": ["Business Development Manager", "Partnerships Manager", "Partner Manager"],
    "Account management": ["Account Manager", "Key Account Manager"],
    "Customer success": ["Customer Success Manager"],
    "Analytics": ["Business Analyst", "Data Analyst", "Revenue Operations Analyst"],
    "Operations": ["Sales Operations Specialist", "Operations Analyst"],
}
FIRST = ["Lucía", "Carlos", "Marta", "Jorge", "Elena", "Pablo", "Sofía", "Diego", "Clara", "Álvaro", "Inés", "Hugo",
         "Nora", "Tomás", "Irene", "Marc", "Julia", "Adrián", "Paula", "Luis", "Emma", "Bruno", "Alba", "Iker"]
LAST = ["García", "Martín", "López", "Sanz", "Romero", "Navarro", "Gil", "Ortega", "Delgado", "Castro", "Vidal",
        "Ramos", "Molina", "Serrano", "Blanco", "Suárez", "Prieto", "Herrera", "Vega", "Lozano"]

# Applications that the demo emails refer to, so the Inbox page has something to match.
STORY = [
    # company, role, role_type, days ago, stage, last update days ago
    ("Northwind Pay", "Account Executive", "Sales", 0, "Applied", 0),
    ("Vaultline Security", "Partner Manager", "Business development", 6, "Applied", 6),
    ("Cobalt Ledger", "Business Development Manager", "Business development", 10, "Applied", 10),
    ("Kestrel Cyber", "Account Manager", "Account management", 8, "Applied", 8),
    ("Tessellate Data", "Business Analyst", "Analytics", 15, "Screening call", 5),
    ("Brightpath Analytics", "Business Analyst", "Analytics", 12, "Applied", 12),
    ("Ember Analytics", "Revenue Operations Analyst", "Analytics", 6, "Applied", 6),
    ("Polaris Exchange", "Partnerships Manager", "Business development", 24, "Hiring manager", 2),
    ("Solstice Payments", "Senior Account Executive", "Sales", 33, "Case study / roleplay", 1),
]


def _d(n: int, today: date) -> str:
    return (today - timedelta(days=int(n))).isoformat()


def load(seed: int = 7, today: date | None = None) -> None:
    rnd = random.Random(seed)
    today = today or date.today()
    db.init()
    db.wipe()
    stages = config.stages()

    for (name, sector, size, hq, prio, dom, ats, slug, status) in COMPANIES:
        err = {"broken": "404: board not found. Check the slug (the company may have changed ATS)",
               "empty": "The board answered but lists no jobs. Normal if they aren't hiring; otherwise check the slug."}.get(status)
        db.insert("companies", {
            "name": name, "sector": sector, "size": size, "hq": hq, "priority": prio,
            "website": f"https://{dom}.example", "careers_url": f"https://{dom}.example/careers",
            "ats": ats, "ats_slug": slug, "description": BLURB[sector],
            "fetch_status": status, "fetch_error": err, "last_fetched": _d(0, today) if status else None})

    # ── contacts
    people = []
    for i in range(24):
        name = f"{FIRST[i % len(FIRST)]} {rnd.choice(LAST)}"
        comp = COMPANIES[rnd.randrange(len(COMPANIES))]
        kind = rnd.choices(["Recruiter", "Hiring manager", "Referral", "Peer"], [5, 3, 2, 2])[0]
        title = {"Recruiter": "Talent Acquisition Partner", "Hiring manager": rnd.choice(["Head of Sales", "Sales Director", "Analytics Lead"]),
                 "Referral": "Account Executive", "Peer": rnd.choice(["Customer Success Manager", "Data Analyst"])}[kind]
        last = rnd.randint(1, 50)
        people.append((name, comp[0]))
        db.insert("contacts", {"name": name, "company": comp[0], "title": title, "kind": kind,
                               "email": f"{name.split()[0].lower()}@{comp[5]}.example",
                               "last_contact": _d(last, today),
                               "next_follow_up": _d(last - 10, today) if kind in ("Recruiter", "Referral") and rnd.random() < .5 else None})

    # ── applications
    locs = ["Madrid", "Madrid", "Barcelona", "Remote (EMEA)", "Lisbon", "Paris"]

    def extras(role_type, applied_days):
        return {"role_type": role_type, "location": rnd.choice(locs),
                "work_mode": rnd.choices(["Hybrid", "On-site", "Remote"], [5, 2, 2])[0],
                "source": rnd.choices(["LinkedIn", "Company website", "Job board", "Referral", "Recruiter", "Copilot"],
                                      [10, 4, 3, 1, 1, 3 if applied_days < 45 else 0])[0],
                "fit": rnd.choices([2, 3, 4, 5], [2, 4, 4, 2])[0],
                "referral": int(rnd.random() < .08), "cover_letter": int(rnd.random() < .3),
                "cv_version": "v2" if applied_days < 40 else "v1"}

    for (company, role, rtype, ago, stage, upd) in STORY:
        row = {"company": company, "role": role, "applied_on": _d(ago, today), "stage": stage, "status": "Active",
               "last_update": _d(upd, today), **extras(rtype, ago)}
        if stage != stages[0]:
            row["first_response"] = _d(ago - 4, today)
            row["next_step"] = {"Screening call": "Prepare case for hiring manager", "Hiring manager": "Second interview",
                                "Case study / roleplay": "Present the business case"}.get(stage)
            row["next_step_date"] = _d(-rnd.randint(1, 4), today)
            row["contact"] = next((p for p, c in people if c == company), None)
        db.insert("applications", row)

    OTHERS = [c[0] for c in COMPANIES if c[0] not in {s[0] for s in STORY}]
    weekly = [3, 4, 5, 4, 6, 7, 6, 8, 9, 7, 10, 9, 11, 8, 7]       # oldest week → this week
    wk0 = today - timedelta(days=today.weekday())
    for w, n in enumerate(weekly):
        week_start = wk0 - timedelta(weeks=len(weekly) - 1 - w)
        for _ in range(n):
            day = week_start + timedelta(days=rnd.choices(range(7), [5, 5, 5, 4, 3, 1, 1])[0])
            if day > today:
                day = today
            ago = (today - day).days
            rtype = rnd.choices(list(ROLES), [5, 4, 2, 2, 4, 2])[0]
            ex = extras(rtype, ago)
            p_int = 0.07 + 0.05 * (ex["fit"] - 3) + 0.30 * ex["referral"] + (0.08 if ex["source"] == "Recruiter" else 0) \
                + (0.06 if rtype == "Analytics" else 0) + (0.04 if ex["cv_version"] == "v2" else 0)
            p_rej = 0.33
            reply = max(1, int(rnd.lognormvariate(2.0, 0.6)))           # median ~7 days
            r = rnd.random()
            row = {"company": rnd.choice(OTHERS), "role": rnd.choice(ROLES[rtype]), "applied_on": day.isoformat(),
                   "stage": stages[0], "status": "Active", "last_update": day.isoformat(), **ex}
            if r < p_int and reply <= ago:
                depth = 1
                while depth < len(stages) - 1 and rnd.random() < 0.5:
                    depth += 1
                last = min(ago, reply + 6 * depth)
                row.update(stage=stages[depth], first_response=_d(ago - reply, today), last_update=_d(ago - last, today))
                if ago - last > 14:
                    row["status"] = rnd.choices(["Rejected", "Ghosted", "Withdrawn"], [7, 2, 1])[0]
            elif r < p_int + p_rej and reply <= ago:
                row.update(status="Rejected", first_response=_d(ago - reply, today), last_update=_d(ago - reply, today))
            elif ago > 25 and rnd.random() < .25:
                row["status"] = rnd.choices(["Ghosted", "Withdrawn"], [5, 1])[0]
            db.insert("applications", row)

    # ── tasks
    for title, due, done, comp in [
        ("Prepare the business case presentation", -2, 0, "Solstice Payments"),
        ("Send thank-you note after the hiring manager call", 0, 0, "Polaris Exchange"),
        ("Ask Marta for a referral", 1, 0, "Kestrel Cyber"),
        ("Update CV with the new analytics project", 3, 0, None),
        ("Research Tessellate's product before the case study", 2, 0, "Tessellate Data"),
        ("Follow up with the recruiter", -5, 1, "Cobalt Ledger"),
    ]:
        db.insert("tasks", {"title": title, "due": _d(-due, today), "done": done, "company": comp, "source": "manual"})

    # ── jobs found on the (fictional) career sites
    titles = ["Account Executive", "Senior Account Executive", "Account Executive, DACH", "Business Development Manager",
              "Partner Manager EMEA", "Customer Success Manager", "Business Analyst", "Data Analyst",
              "Revenue Operations Analyst", "Sales Operations Specialist", "Key Account Manager", "Head of Sales",
              "Junior Sales Representative", "Software Engineer", "Senior Backend Engineer", "Product Designer",
              "Legal Counsel", "Marketing Manager", "Account Manager, Italy", "Strategic Partnerships Lead"]
    places = ["Madrid", "Madrid, Spain", "Barcelona", "Remote - EMEA", "Berlin", "London", "Lisbon", "Paris", "Remote - Europe"]
    n = 0
    for (name, sector, *_rest, ats, slug, status) in COMPANIES:
        if status != "ok":
            continue
        for _ in range(rnd.randint(3, 8)):
            t = rnd.choice(titles)
            posted = rnd.randint(0, 50)
            first_seen = min(posted, rnd.randint(0, 35))
            closed = _d(rnd.randint(0, first_seen), today) if first_seen > 10 and rnd.random() < .35 else None
            desc = f"{BLURB[sector]} You'll work with customers across Europe."
            if "DACH" in t or rnd.random() < .08:
                desc += " Fluent German is required."
            if "Italy" in t:
                desc += " Native Italian speaker."
            n += 1
            db.insert("jobs", {"company": name, "ats": ats, "ext_id": f"demo-{n}", "title": t, "location": rnd.choice(places),
                               "url": f"https://{name.lower().replace(' ', '')}.example/careers/{n}",
                               "posted_on": _d(posted, today), "description": desc,
                               "first_seen": _d(first_seen, today), "last_seen": _d(0, today), "closed_on": closed,
                               "status": rnd.choices(["New", "Saved", "Dismissed"], [8, 1, 1])[0]})
    jobs.rescore()
    db.execute("UPDATE companies SET jobs_found = (SELECT COUNT(*) FROM jobs j WHERE j.company = companies.name "
               "AND j.closed_on IS NULL) WHERE fetch_status = 'ok'")

    inbox.ingest(inbox.demo_messages(today))
