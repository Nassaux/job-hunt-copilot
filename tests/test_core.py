from datetime import date, timedelta

import pandas as pd
import pytest

from copilot import analytics as an, config, fetchers, inbox, scoring

TODAY = date(2026, 12, 17)
JOBS_CFG = {
    "include_titles": ["account executive", "analyst"], "exclude_titles": ["intern"],
    "locations": ["Madrid"], "remote_ok": True, "remote_words": ["remote"],
    "scoring": {"weights": {"title": 40, "location": 20, "seniority": 10, "freshness": 15, "company_priority": 15},
                "title_keywords": {"account executive": 1.0, "analyst": 0.6},
                "seniority": {"prefer": ["senior"], "avoid": ["junior"]},
                "languages": ["English", "Spanish"], "language_penalty": 30},
}


# ── scoring ──────────────────────────────────────────────────────────────────
def test_match_rules():
    assert scoring.is_match("Senior Account Executive", "Madrid, Spain", JOBS_CFG)
    assert scoring.is_match("Data Analyst", "Remote - EMEA", JOBS_CFG)
    assert not scoring.is_match("Data Analyst Intern", "Madrid", JOBS_CFG)
    assert not scoring.is_match("Account Executive", "Berlin", JOBS_CFG)
    assert not scoring.is_match("Software Engineer", "Madrid", JOBS_CFG)


def test_score_orders_sensibly():
    best, _ = scoring.score("Senior Account Executive", "Madrid", "", TODAY.isoformat(), 1, JOBS_CFG, TODAY)
    mid, _ = scoring.score("Data Analyst", "Remote", "", (TODAY - timedelta(days=20)).isoformat(), 3, JOBS_CFG, TODAY)
    assert 90 <= best <= 100 and best > mid


def test_language_penalty():
    plain, _ = scoring.score("Account Executive", "Madrid", "Great team.", None, None, JOBS_CFG, TODAY)
    german, why = scoring.score("Account Executive", "Madrid", "Fluent German is required.", None, None, JOBS_CFG, TODAY)
    assert plain - german == 30 and "German" in why
    assert scoring.foreign_language("Native Spanish speaker", JOBS_CFG) is None   # a language you have


# ── fetchers (offline: parse sample payloads shaped like the real feeds) ────
def test_parsers():
    gh = fetchers.parse_greenhouse({"jobs": [{"id": 1, "title": "AE", "location": {"name": "Madrid"},
                                              "absolute_url": "u", "first_published": "2026-12-01T10:00:00Z",
                                              "content": "&lt;p&gt;Hi&lt;/p&gt;"}]})
    assert gh[0].posted_on == "2026-12-01" and gh[0].location == "Madrid" and gh[0].description == "Hi"
    lv = fetchers.parse_lever([{"id": "a", "text": "BDM", "hostedUrl": "u", "createdAt": 1764547200000,
                                "workplaceType": "remote", "categories": {"location": "Madrid"}}])
    assert lv[0].location == "Madrid | Remote" and lv[0].posted_on == "2025-12-01"
    ab = fetchers.parse_ashby({"jobs": [{"id": "x", "title": "Analyst", "location": "Barcelona", "isListed": True,
                                         "jobUrl": "u", "publishedAt": "2026-11-30T00:00:00.000Z"},
                                        {"id": "y", "title": "Hidden", "isListed": False}]})
    assert len(ab) == 1
    wk = fetchers.parse_workable({"jobs": [{"shortcode": "S1", "title": "CSM", "url": "u", "telecommuting": True,
                                            "locations": [{"city": "Madrid", "country": "Spain"}], "published_on": "2026-12-02"}]})
    assert wk[0].location == "Madrid, Spain | Remote"
    pe = fetchers.parse_personio("<workzag-jobs><position><id>7</id><name>AE</name><office>Madrid</office>"
                                 "<createdAt>2026-12-03T09:00:00+00:00</createdAt></position></workzag-jobs>", "acme")
    assert pe[0].url == "https://acme.jobs.personio.de/job/7" and pe[0].posted_on == "2026-12-03"


def test_workday_parser():
    wd = fetchers.parse_workday({"jobPostings": [
        {"title": "Account Executive", "externalPath": "/job/Madrid/AE_R123", "locationsText": "Madrid",
         "postedOn": "Posted 3 Days Ago", "bulletFields": ["R123"]}]}, "acme.wd3.myworkdayjobs.com", "Careers", TODAY)
    assert wd[0].ext_id == "R123" and wd[0].posted_on == "2026-12-14"
    assert wd[0].url == "https://acme.wd3.myworkdayjobs.com/en-US/Careers/job/Madrid/AE_R123"


@pytest.mark.parametrize("url,expected", [
    ("https://boards.greenhouse.io/acme/jobs/123", ("greenhouse", "acme")),
    ("https://job-boards.eu.greenhouse.io/acme", ("greenhouse", "acme")),
    ("https://jobs.lever.co/acme-inc", ("lever", "acme-inc")),
    ("https://jobs.ashbyhq.com/acme", ("ashby", "acme")),
    ("https://acme.recruitee.com/o/sales", ("recruitee", "acme")),
    ("https://apply.workable.com/acme/", ("workable", "acme")),
    ("https://acme.jobs.personio.de", ("personio", "acme")),
    ("https://acme.wd3.myworkdayjobs.com/en-US/External_Careers", ("workday", "acme.wd3/External_Careers")),
    ("https://acme.com/careers", None),
])
def test_detect(url, expected):
    assert fetchers.detect(url) == expected


def test_unknown_ats_is_flagged():
    with pytest.raises(fetchers.FetchError):
        fetchers.fetch("taleo", "acme")


# ── inbox rules ─────────────────────────────────────────────────────────────
def test_classify_default_rules():
    rules = config.defaults()["inbox"]["rules"]
    c = lambda s, sub, snip="": (inbox.classify(s, sub, snip, rules) or {}).get("name")
    assert c("x@acme.com", "Your application", "Unfortunately we will not be moving forward") == "Rejection"
    assert c("noreply@shl.com", "Complete your assessment") == "Assessment / personality test"
    assert c("jobalerts-noreply@linkedin.com", "30 new jobs") == "LinkedIn job alert"
    assert c("x@acme.com", "Thank you for applying") == "Application received"
    assert c("x@acme.com", "Let's schedule a call", "Please share your availability") == "Interview invite"


def test_match_company_by_domain_and_name():
    comps = pd.DataFrame({"name": ["Acme Pay", "Zeta"], "website": ["https://www.acmepay.com", ""]})
    assert inbox.match_company("Jobs <jobs@acmepay.com>", "Hi", "", comps) == "Acme Pay"
    assert inbox.match_company("noreply@ats.io", "Your application to Zeta", "", comps) == "Zeta"
    assert inbox.match_company("noreply@ats.io", "Hello", "", comps) is None


# ── analytics: counts use everything, rates only mature applications ──────
def _apps(rows):
    cols = ["id", "company", "applied_on", "stage", "status", "last_update", "first_response"]
    return pd.DataFrame([dict(zip(cols, r)) for r in rows])


def test_rates_ignore_recent_applications():
    cfg = config.defaults()
    cfg["analytics"]["mature_after_days"] = 14
    d = lambda n: (TODAY - timedelta(days=n)).isoformat()
    rows = [(i, "A", d(30), "Applied", "Rejected", d(25), d(25)) for i in range(5)]          # old, answered
    rows += [(i + 5, "B", d(30), "Applied", "Active", d(30), None) for i in range(5)]       # old, silent → ghosted
    rows += [(i + 10, "C", d(2), "Applied", "Active", d(2), None) for i in range(10)]      # brand new
    a = an.prepare(_apps(rows), TODAY, cfg)
    k = an.kpis(a, cfg, TODAY)
    assert k["n"] == 20                       # counts: everything
    assert k["answer_rate"] == 0.5            # rates: only the 10 mature ones (not 5/20)
    assert k["ghost_rate"] == 0.5
    assert (a["outcome"] == "Waiting").sum() == 10


def test_funnel_counts_reached_stages():
    cfg = config.defaults()
    d = lambda n: (TODAY - timedelta(days=n)).isoformat()
    a = an.prepare(_apps([(1, "A", d(40), "Hiring manager", "Rejected", d(10), d(30)),
                          (2, "B", d(40), "Screening call", "Active", d(3), d(30)),
                          (3, "C", d(40), "Applied", "Rejected", d(35), d(35))]), TODAY, cfg)
    f = an.funnel(a, cfg["pipeline"]["stages"]).set_index("stage")
    assert f.loc["Applied", "reached"] == 3 and f.loc["Screening call", "reached"] == 2
    assert f.loc["Hiring manager", "reached"] == 1 and f.loc["Hiring manager", "rejected_here"] == 1
