# Case study: running a job search like a sales pipeline

## The problem

A job search is a funnel: target companies → find openings → apply → get answers → interviews → offer.
Most people track it in a spreadsheet that answers *"what did I send?"* but not the questions that
change what you do next:

- Am I applying enough, and is it working?
- Which kinds of applications get answers (role, source, referral, CV version…)?
- Where do processes die: before any answer, or after the first interview?
- Which new jobs are worth my time today, and which companies did I lose track of?

Having worked in B2B sales on the analytical side (targeting, funnel reporting, SDR performance), I
treated the search the way I'd treat a sales pipeline, and built the tool to manage and measure it.
This repo is the open, simplified version of the tool I use for my own search.

## What it does

| Question | Where it's answered |
|---|---|
| What should I do today? | Dashboard → *Today's focus*: overdue to-dos, interviews, follow-ups due, emails to review, broken career sites |
| How much am I applying, and what happened? | Weekly applications stacked by outcome (or any column) |
| Where do processes stop? | Funnel by stage + "where processes stopped" (rejected / ghosted / withdrawn, per stage) |
| What works? | Answer and interview rate by role type, source, referral, CV version… with small groups flagged |
| Am I getting better? | Rate per week applied, with weeks still too recent drawn pale |
| Which jobs should I look at? | Jobs fetched from company career sites, filtered and scored 1-100 with the reason shown |

## Key decisions

**1. Counts use everything; rates only use mature applications.**
The most common reporting mistake with pipelines: an application sent three days ago hasn't had time to
get an answer, so including it in the answer rate makes the rate drop whenever you're busy. The app
only counts applications older than the day by which 80% of answers arrive (learned from the data,
kept between 7 and 30 days, or fixed by the user). The ghosted rate waits for the ghosting delay
instead. Same logic as cohort analysis in sales: you don't judge last week's leads on this week's
conversion.

**2. "Furthest stage reached" and "status" are two separate fields.**
A candidate rejected after the hiring-manager interview still *reached* that stage. Keeping both makes
the funnel correct (it counts everyone who reached a stage) and lets the app show where processes stop.

**3. Ghosting is calculated, not typed.** Nobody updates a tracker to say "they never answered".
An application that's still active with no news for 21 days (configurable) counts as ghosted.

**4. Small groups are flagged, not hidden.** "Referrals: 100% answer rate" based on two applications
is noise. Groups below a minimum size are drawn pale, and the overall average is shown as a reference
line, so the chart doesn't over-sell a pattern.

**5. Jobs come from career-site feeds, not scraping.** Most companies publish their openings through an
applicant-tracking system (Greenhouse, Lever, Workday…) with a public feed. Reading those feeds is
reliable and allowed; scraping LinkedIn is neither. Each refresh records the health of every source
(OK / empty / broken / stale), because a silently broken source looks exactly like "no new jobs".

**6. The score explains itself.** Title fit, location, seniority, freshness and company priority, minus a
penalty if the ad requires a language you don't speak. Every job shows *why* it scored what it did, and
every weight is editable, so the user can disagree with the score and fix it.

**7. Suggestions, not automation, for email.** The inbox reader sorts emails with plain rules and
*suggests* the update (e.g. "Set status → Rejected"). Nothing changes until the user presses Apply:
a misread email shouldn't silently corrupt the data.

**8. Everything personal is configuration.** Stages, statuses, columns, analytics rules, search keywords
and email rules live in one YAML file, editable from a Settings page. Someone else can make it fit
their search without touching the code.

## How it's built

- **Python, pandas, Streamlit, Altair, SQLite.** One local database file, no server, no account.
- **Logic separated from the UI.** `copilot/` holds the analytics, scoring, fetchers and email rules
  as plain Python, covered by offline tests; `views/` is only presentation.
- **Readable data model.** Six tables (companies, contacts, applications, jobs, tasks, inbox) linked by
  company name, so the data can be queried in SQL or exported to Excel as-is.
- **The online demo is the same code** running in the browser with WebAssembly (stlite), rebuilt by
  GitHub Actions on every push, with fictional data.

## Limitations and next steps

- Companies that host jobs on their own website (or on Taleo / SuccessFactors) can't be fetched yet.
- Gmail only; Outlook would need its own reader.
- The answer-rate comparisons are descriptive. With more data, a significance test per group (the
  fuller version I use has one) would separate real patterns from luck.
