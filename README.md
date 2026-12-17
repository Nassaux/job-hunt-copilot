# 🧭 Job Hunt Copilot

**Run your job search like a sales pipeline.** A Streamlit app that tracks your applications,
finds matching jobs straight from company career sites, reads your job emails, and tells you honestly
what's working.

![Tests](https://github.com/Nassaux/job-hunt-copilot/actions/workflows/pages.yml/badge.svg) · 🚧 Work in progress, see [Status](#status) · 📄 [Case study: the design decisions](docs/CASE_STUDY.md)

### ▶ [Try the live demo](https://nassaux.github.io/job-hunt-copilot/) · runs in your browser, nothing to install

![Job Hunt Copilot tour](docs/demo.gif)

> Everything you see is **demo data**: fictional companies (`.example` domains), fictional people,
> generated outcomes. It loads on first run so you can click around; one button clears it.
>
> The online demo is the same code running inside your browser (Streamlit on WebAssembly, via
> [stlite](https://github.com/whitphx/stlite)), rebuilt by GitHub Actions on every push
> ([`demo/build.py`](demo/build.py)). Fetching jobs and reading Gmail need the downloaded version.

---

## What it does

| Page | What you get |
|---|---|
| 🏠 **Dashboard** | One screen: this week vs your weekly goal, answer & interview rates, *Today's focus* (overdue to-dos, interviews coming up, follow-ups due, emails to review, broken career sites), the best new matching jobs, weekly activity and the funnel. |
| 📨 **Applications** | A spreadsheet-style tracker that saves as you type, plus an analytics tab: weekly volume by outcome, the funnel stage by stage, where processes stop, answer/interview rate by any column, cohort trend, time to answer. |
| 💼 **Jobs** | Pulls open jobs from the public job-board feeds of the companies in your database, marks the ones that match your search, scores them 1-100 and explains the score. Flags career sites that broke. Set a job to *Applied* and it lands in your tracker. |
| 🏢 **Companies & contacts** | Your database. Add a company and it looks up the site's description and finds its job board. One-click LinkedIn / Google searches to find recruiters and hiring managers. |
| 📬 **Inbox** | Reads Gmail (read-only), sorts job emails with rules you control (rejection, interview invite, assessment, LinkedIn message…) and suggests the update. Nothing changes until you press *Apply*. |
| ⚙️ **Settings** | Stages, statuses, columns, analytics rules and email rules, all editable in the app. |

<table><tr>
<td><img src="docs/dashboard.png" alt="Dashboard"></td>
<td><img src="docs/tracker.png" alt="Tracker"></td>
</tr><tr>
<td><img src="docs/jobs.png" alt="Jobs"></td>
<td><img src="docs/inbox.png" alt="Inbox"></td>
</tr></table>

## The one rule that keeps the numbers honest

**Counts use every application. Rates only use *mature* ones.**

An application you sent three days ago hasn't had time to get an answer. If it counts in your
answer rate, a busy week makes your rate drop, just because you were busy. So rates only count
applications older than the day by which most answers arrive. By default that day is learned from
your own data (when 80% of your answers had come in, kept between 7 and 30 days), and you can fix it
instead in Settings. The ghosted rate waits for the ghosting delay (21 days by default), since
nobody can be ghosted before that.

The *Am I getting better?* chart shows the same idea per week: recent weeks are drawn pale because
their rate will still go up.

![Analytics](docs/analytics.png)

## Run it on your computer

The [live demo](https://nassaux.github.io/job-hunt-copilot/) is the quickest way to look around.
To use it for your own job search (real data saved, job fetching, Gmail), download it:

1. Click **Code → Download ZIP** above (or `git clone` the repo) and unzip it.
2. Double-click **`run.bat`** (Windows) or run **`./run.sh`** (macOS / Linux). You need
   [Python 3.10+](https://www.python.org/downloads/).

The first start installs what it needs (about a minute), then the app opens in your browser with the
demo data. When you're ready:

1. **Settings → Data → Start with an empty database.**
2. **Companies → Import companies → Add the 100 companies**: a starter list of the largest listed tech
   companies in Europe ([`examples/european_tech_100.csv`](examples/european_tech_100.csv), roughly
   largest first), or import your own list.
3. **Jobs → Sources → Find job boards**, then **Refresh all career sites**.
4. Add your applications, or import your spreadsheet on the Applications page.

## Make it yours

Everything personal lives in **one file**, `config/settings.yaml`. The Settings page writes it for you;
you can also edit it by hand. It only stores what you changed compared with
[`config/default.yaml`](config/default.yaml), which documents every option.

| You want to… | Where |
|---|---|
| Rename / add / remove hiring stages (e.g. add "Roleplay") | Settings → Pipeline |
| Add a column to your tracker (e.g. "Interview language") and analyse by it | Settings → Columns, tick *Compare* |
| Change when an application counts as ghosted, or when to follow up | Settings → Pipeline |
| Change how long before an application counts in the rates | Settings → Analytics |
| Change the job search (titles, places, remote) or the scoring | Jobs → Search & scoring |
| Ignore personality-test emails, add a rule for your favourite recruiter | Settings → Inbox rules |
| Go back to the defaults | Delete `config/settings.yaml` |

## How jobs are found

No scraping and no LinkedIn: most companies run their careers page on an applicant-tracking system
(ATS) that publishes a free public feed of open jobs. Paste a company's careers link and the ATS is
detected; or let *Find job boards* try each company's name on every one. Large companies often use
Workday, which can't be guessed from the name: paste their careers link instead.

| ATS | Careers link | Status |
|---|---|---|
| Greenhouse | `boards.greenhouse.io/acme` | ✅ |
| Lever | `jobs.lever.co/acme` | ✅ |
| Ashby | `jobs.ashbyhq.com/acme` | ✅ |
| SmartRecruiters | `jobs.smartrecruiters.com/Acme` | ✅ |
| Recruitee | `acme.recruitee.com` | ✅ |
| Workable | `apply.workable.com/acme` | tested on sample payloads |
| Personio | `acme.jobs.personio.de` | tested on sample payloads |
| Workday | `acme.wd3.myworkdayjobs.com/Careers` | tested on sample payloads |

Each refresh records the board's health: **✅ OK**, **⚠️ Empty** (answers but lists nothing),
**❌ Broken** (the fetch failed, with the reason), **⏳ Stale** (not refreshed for a week). Broken
boards show on the dashboard. Jobs that disappear from a board are marked closed.

**Score (1-100)** = weighted mix of title fit, location, seniority, freshness and company priority,
minus a penalty when the ad asks for a language you don't speak. Every job shows *why* it got its
score, and every weight and keyword is editable.

Another ATS (Workday, Taleo, a custom site)? Add one function to
[`copilot/fetchers.py`](copilot/fetchers.py) that returns a list of jobs.

## Gmail (optional)

Read-only access through your own Google Cloud OAuth client. The steps are on the Inbox page
(about 5 minutes). The credentials and token stay on your computer and are git-ignored. Rules are
checked top to bottom; actions are `todo`, `status` (e.g. set Rejected), `advance` (next stage +
to-do), `log` and `skip`. Without Gmail, the page works with sample emails.

## Under the hood

```
app.py                  navigation
ui.py                   shared Streamlit pieces (auto-saving tables, chart style, weekly chart, funnel)
views/                  one file per page
copilot/
  config.py             defaults + your overrides
  db.py                 SQLite (data/copilot.db): companies, contacts, applications, jobs, tasks, inbox
  analytics.py          outcomes, mature window, KPIs, funnel, groups, cohorts (pure pandas)
  fetchers.py           one parser per ATS, URL detection
  jobs.py               refresh, closed-job tracking, rescoring
  scoring.py            match rules and the 1-100 score
  inbox.py              email rules, company matching, Gmail reader
  enrich.py             website description, search links
  demo.py               fictional demo data
demo/build.py           packs the app into a static page for the online demo
tests/                  pytest, offline
```

- **Python, pandas, Streamlit, Altair, SQLite.** No server, no account; your data is one file you can
  open in any SQLite browser or export to Excel from Settings.
- `copilot/` has no Streamlit code, so the logic can be tested (`pytest`) and reused in a notebook.
- Companies are linked by name, which keeps the tables readable in SQL; renaming a company updates
  every table.

## Status

🚧 **Work in progress (v0.1).** Everything above works; the roadmap:

- [ ] Live-test the Workable, Personio and Workday readers on more companies
- [ ] Taleo / SuccessFactors job boards
- [ ] Outlook reader for the inbox
- [ ] Import for contacts (applications and companies already import)
- [ ] Significance test per group in the analytics (is this difference real or luck?)

Ideas and bug reports are welcome as issues.

## About

This is the open, simplified version of the tool I use for my own job search. My version goes further
(it syncs with my Excel tracker, tracks outreach to recruiters, reads more job boards and measures how
long job posts stay online). If you're curious about it or about the analytics behind it, get in touch
through [my GitHub profile](https://github.com/Nassaux).

## License

MIT
