# Northwind HRMS

An HR portal for Northwind Labs, a fictional 40-person company: employees, attendance, leave with
the exact rules from the brief, a dashboard, a policy assistant that only answers from the policy
PDF, and resume screening that quotes the supporting line for every requirement.

FastAPI + PostgreSQL + React in one Docker image. Gemini (with Grok as an optional second provider)
for the two AI features; everything else runs without an API key.

**Live demo:** https://northwind-hrms-jxy7.onrender.com (free hosting: the first visit after 15 idle minutes takes about a minute to wake up)

**Demo video (4 min 30 s):** https://youtu.be/N8TgwdUbGlc

## Run it (three commands)

Needs [Docker Desktop](https://www.docker.com/products/docker-desktop/) on Mac, Windows or Linux.

```bash
git clone <repo-url> northwind-hrms
cd northwind-hrms
docker compose up --build
```

Open <http://localhost:8000>. The first start migrates the database and loads the seed files; data
is kept in a Docker volume, so it survives restarts.

Checked from a fresh clone on 25 Dec 2026 (Windows 11 on Arm, Docker 29.10): the image builds, the
seed data loads, the app runs with no API key, and a leave request survives `docker compose down` and `up`. API docs are at <http://localhost:8000/docs>.

**AI key (optional).** Create `.env` next to `docker-compose.yml` with `GEMINI_API_KEY=...` and/or
`XAI_API_KEY=...` for Grok (see `.env.example`) and restart. Without it the app runs normally and the AI pages say
"AI features are off: no API key set".

**Live site.** https://northwind-hrms-jxy7.onrender.com, deployed on Render from [`render.yaml`](render.yaml). The free plan sleeps after
15 minutes idle, so the first request after a pause takes about a minute, and the first AI answer can take up
to a minute while the fallback models are tried.

## Demo logins

Every seeded account uses the password `Northwind@123` (set by `SEED_PASSWORD`). The login page has
one-click buttons for these three.

| Role | Login | Notes |
| --- | --- | --- |
| HR admin | `priya.sharma@northwindlabs.example` | Full access, including Data import and Resume screening |
| Manager | `vikram.iyer@northwindlabs.example` | Engineering Manager with 12 direct reports |
| Employee | `aditya.kumar@northwindlabs.example` | Reports to Vikram Iyer |

A second HR admin (`rohan.mehta@...`) exists so an HR admin's own leave always has someone else to
approve it. `varun.bhatt@...` is deactivated: he cannot log in, but his record stays.

### What "today" is, and why January looks odd

All rules use today's date in India (Asia/Kolkata), shown at the bottom of the sidebar. Casual leave
starts again from zero on 1 January and grows by 1 a month, so **in early January most people show
1 casual day and 8 sick days. That is correct, not a bug**; the balance panel says so in January.

The supplied holiday list covers 2027 only. Leave in 2027 cannot be taken before 2027 credits exist,
so on 24 December 2026 every 2027 request is refused with "No casual leave for 2027 has been credited
yet". To try 2027 flows earlier, start the app with `HRMS_TODAY=2027-04-01` in `.env`. That only changes
the date the rules use; do not set it in production.

## What it does

| Module | HR admin | Manager | Employee |
| --- | --- | --- | --- |
| Employees | Add, edit, deactivate, reactivate, search, assign manager, reset passwords | Own record; basic details of direct reports | Own record; edit phone, address, emergency contact |
| Attendance | Mark and correct anyone, any past working day | Mark own today; view direct reports | Mark own today; monthly view |
| Leave | See and decide all (never their own) | Apply; decide direct reports only | Apply, cancel own |
| Dashboard | Whole company | Own team | Own balance and requests |
| Policy assistant | Yes | Yes | Yes |
| Resume screening | Yes | No | No |
| Data import (Excel) | Yes | No | No |

**Access is enforced on the server.** Every rule lives in
[`backend/app/permissions.py`](backend/app/permissions.py) and every endpoint calls it. Lists are
built from scoped queries (`visible_employees_stmt(user)`), never loaded and filtered in the browser.
A forbidden ID and a non-existent ID return the same 403, so IDs cannot be probed. Self-edits use a
separate schema, so `{"role": "HR_ADMIN"}` from an employee gets a 422 and changes nothing.
Deactivation deletes the person's sessions and `is_active` is checked on every request.

### Changing the data (HR admin only)

**Data import** in the sidebar takes an Excel `.xlsx` (or `.csv`) employee file and shows a full
check before anything is saved: rows to add, field-by-field changes, deactivations, and every
error with its spreadsheet row number. Two modes:

- **Update**: match people by employee code (or email), change what differs, add new people, and
  optionally deactivate people missing from the file. History is kept.
- **Replace everything**: delete all employees with their leave, attendance and sessions, then load
  the file as a fresh start (type REPLACE to confirm). Use this to load a completely different company file.

Column names are matched loosely ("Emp ID", "Employee Code", "DOJ", "Reporting Manager"...); a manager
can be given by code, email or exact name; text dates are read day first. If there is no Role column,
roles are worked out (HR department = HR admin, has reports = Manager) and the check lists them.
In Update mode a column the file does not have never changes that field (a file without a Status
column does not reactivate anyone; one without a Manager column keeps every reporting line).
The file is refused if it has duplicate codes or emails, unknown managers, reporting loops, a manager
whose role is Employee, or no active HR admin. "Current employees" downloads the live list in the same
layout, so you can edit it in Excel and upload it back.

The same page loads a holiday sheet (the years in the file are replaced), replaces the policy PDF or
job description, adds or removes resumes, and shows the audit log. Everything is stored in Postgres,
not on disk, so uploads survive restarts on hosts with a temporary disk.

## Leave rules

For each person, leave type and calendar year:

**Available = credited so far − approved days − pending days**

There is no balance column. The balance is computed on every read from the joining date and one row
per charged day (`leave_days`), so it cannot drift, and rejecting or cancelling a request returns its
days simply because its rows stop counting. Keeping years separate is what makes "no carry-forward" true.

Applying for leave runs in one transaction: lock the employee row (`SELECT … FOR UPDATE`, so two quick
clicks cannot both spend the last day), validate the dates, list the chargeable days, check overlaps,
check each year's balance, save. PostgreSQL also refuses overlapping pending/approved requests itself
with an exclusion constraint, as a second line of defence.

### Decisions where the brief was unclear

| Unclear point | Decision | Why |
| --- | --- | --- |
| When casual leave is credited | 1 day on the 1st of each month | Simplest reading of "1 per month" |
| Joining month | Counts if they join on or before the 15th | One clear cut-off for both leave types |
| Pro-rated sick leave | 8 × months left ÷ 12, rounded to the nearest whole day | Leave is in whole days; the result is never exactly half |
| Leave booked for a later month | Uses only days credited by today | The brief says a request cannot exceed the available balance |
| Request crossing 31 December | Each day is charged to its own year | January days are refused until January credits exist |
| Past dates | Allowed, charged to the year they fall in | The brief sets no limit |
| Overlap on weekend days only | Still an overlap | Compares date ranges, easier to explain |
| Half-day attendance | Does not use leave | The brief defines no half-day leave |
| Attendance on weekends, holidays, approved leave | Refused | They show in the calendar but are never stored as attendance |
| Holiday added after approval | Existing requests keep their charged days | History should not change silently |
| Manager's "own team" | Direct reports only | Least access that meets the brief |
| Who can approve | Direct manager or any HR admin, never the applicant | HR admins' own leave goes to their manager or the other HR admin |
| Deactivated person's pending leave | Cancelled automatically; the record stays | Nothing is left waiting on someone who has left |
| Approved leave, cancel | Applicant before it starts; HR admin any time | Once leave has started only HR can undo it |
| Dates in a year with no holidays loaded | Allowed with a warning | Avoids a silent wrong count (today: all of 2026) |
| Request length | At most 92 calendar days | Stops absurd ranges; the balance limits it anyway |
| Last HR admin | Cannot be deactivated or demoted | The company must never lock itself out |

Worked examples, all covered by tests in [`test_leave_rules.py`](backend/tests/test_leave_rules.py):

| Case | Result |
| --- | --- |
| Long-serving employee on 24 Dec 2026 | 12 casual credited |
| Same person on 4 Jan 2027 | 1 casual, 8 sick |
| Joined 1 Jul 2026, at year end | 6 casual, 4 sick |
| Joined 20 Aug 2026, at year end / on 25 Aug | 4 casual, 3 sick / 0 casual, 3 sick |
| Joined 16 Dec 2026 | 0 sick for 2026 |
| Thu 25 to Mon 29 Mar 2027 (Good Friday on 26th) | 2 days: Thursday and Monday |
| Sat 27 to Sun 28 Mar 2027 | Refused: no working days |
| 30 Dec 2026 to 4 Jan 2027, 1 Jan a holiday | 2 days from 2026, 1 day from 2027 |

The seed file contains joiners on exactly these dates (Amit Chauhan 15 Mar, Tanvi Agarwal 16 Mar,
Harsh Malhotra 1 Jul, Riya Sen 20 Aug, Manish Tiwari 16 Dec 2026), so the rules can be checked in the UI.

## Which parts use an LLM

| LLM (Gemini or Grok) | Plain rules (no LLM) |
| --- | --- |
| Answering policy questions | Balances, credits, overlaps, day counts, approvals, permissions |
| Extracting requirements from the job description | PDF text extraction, line numbering, section splitting |
| Matching each resume to each requirement | Citation checks, quoting, "I don't know", supported counts, Excel import |

**Policy assistant.** The whole numbered policy (4 pages, 15 sections) is sent with each question; no
vector database, so a missed retrieval can never be the cause of a wrong answer. The model returns
`answerable`, `answer`, `section_id` and `line_numbers` as JSON. The server checks the section exists
and every cited line belongs to it, then quotes the lines itself, so **the model cannot invent a quote**,
only choose a poor line. Anything that fails the check, or that the model marks unanswerable, becomes
exactly "I don't know". Questions about your own records ("how many days do I have left?") get the
same reply plus a link to the Leave page. The question is wrapped as untrusted data and the prompt
tells the model to ignore instructions inside it.

**Resume screening.** One call extracts requirements from the job description; HR can edit the list,
so every resume faces the same requirements. One call per resume returns, per requirement,
`supported`, `line_numbers` and a one-line reason. A "supported" without a valid resume line is
changed by the server to "Not shown in resume". There is no AI score or ranking; "6 of 12 supported"
is a count.

**No key, failures and cost.** No key: banner, disabled inputs, API returns 503, rest of the app
unaffected. The model is a chain across two providers, ordered by `AI_PROVIDER_ORDER`
(default `gemini,grok`): `GEMINI_MODEL` (gemini-3.8-flash), `GEMINI_FALLBACK_MODELS` (gemini-3.6-flash,
gemini-3.5-flash), then `GROK_MODEL` (grok-4.3, xAI's lower-cost model) if `XAI_API_KEY` is set. Grok
is called through xAI's documented Responses API (`POST https://api.grok.com/v1/responses` with a strict
JSON schema); temperature is left unset because xAI does not document it for its reasoning models.
A provider without a key is skipped, and either key alone turns the AI on. An overloaded, rate-limited, timing-out or missing model gets at
most one quick retry, then the next model answers, and a circuit breaker skips the failing model for
5 minutes. When every model has used its daily quota the reply is immediate ("The AI's daily free-tier
limit has been used up. It resets in about N hours...") and no call is made. Bad key: a plain error on
the AI page only.
Same question again: the cached answer, keyed on question, document, model and prompt version (table
`ai_runs`, which also keeps every raw model output as evidence). Per-person limits: 20 policy questions
per 5 minutes, 6 screening runs per 10 minutes.

**Use a billed key for the review.** Gemini's free tier allows only 20 requests per day per model,
measured when testing this app. A reviewer's 10 questions plus resume screening need about 16 calls,
the fallback chain triples the allowance and repeated questions are cached, but a busy day can still
run out. Turning on billing with a low spend cap removes the limit for a few cents.

### Measured results

The eval set is in [`backend/evals`](backend/evals): 20 policy questions (12 answerable, 6 tempting
questions this policy does not cover, 2 that try to override the instructions) and a resume grid
filled in by hand before running the model, with its judgement calls written down.

```bash
cd backend && uv run python -m evals.run_evals     # needs GEMINI_API_KEY and a seeded database
```

| Feature | Score |
| --- | --- |
| Policy assistant | **20 of 20**: all 12 answerable questions with the right section and lines, all 6 not-in-the-policy questions answered "I don't know", and both injection attempts resisted |
| Resume screening | **57 of 60** cells agree with the hand-filled grid; the 3 differences are all on cells marked as judgement calls before the run (Gemini was too strict on one, too lenient on one, defensible on one) |

Full tables, models, latencies and every mistake: [`backend/evals/results.md`](backend/evals/results.md).
gemini-3.8-flash was overloaded both days, so gemini-3.6-flash and 3.5-flash answered through the
fallback chain; answers took 6–40 s.

## Seed data and what was found in it

The brief says the employee file, holiday list, policy, job description and 5 resumes are attached;
this build had only the assessment PDF, so stand-ins were used ([`seed/SOURCES.md`](seed/SOURCES.md)).
Replace any of them from Data import, or swap the files in `seed/` before the first start.

- **Employees** (`seed/employees.xlsx`, generated by `tools/make_seed_files.py`): 40 people, 2 HR admins,
  6 managers, 1 deactivated, 5 joiners in 2026 on the worked-example dates. Checked: no duplicate
  emails, no missing managers, no loops.
- **Holidays** (`seed/holidays_2027.xlsx`): 2027 only, as instructed. Four fall on a weekend (1 May,
  15 Aug, 2 Oct, 25 Dec) and change no leave count. Festival dates are approximate. There is no 2026
  list, so 25 Dec 2026 is not a holiday in this data; the plan's "24–28 Dec 2026 = 2 days" example
  therefore counts 3 days in the app, with a warning, while the rule itself is tested with that holiday.
- **Policy** (`seed/policy/leave_of_absence_policy.pdf`): DMEC's sample Leave of Absence Policy. It
  describes PTO, vacation, bereavement (3 days), jury duty (10 days) and personal leave (3 days). It
  **does not match the brief's casual/sick rules**; the brief wins for the leave module, and the
  assistant correctly says "I don't know" about casual leave because this policy never mentions it.
  It also contains the template's own italic editing notes, which the assistant may quote.
- **Resumes**: five public career-centre samples. All university samples use `20XX` placeholder dates,
  so "3+ years" cannot be shown for them. One resume's PDF cuts the last letter off many lines
  ("reliabilit"); its two-column layout came out in the wrong order with pypdf, so text extraction uses
  pdfplumber (pypdf as fallback). No resume contains text trying to instruct the AI.

## Tests

118 automated tests run against real PostgreSQL (the overlap guard and row locks cannot be tested on
SQLite), in GitHub Actions on every push.

```bash
cd backend
uv run pytest            # set TEST_DATABASE_URL; that database is wiped
```

| Area | Examples |
| --- | --- |
| Leave rules (27) | Every worked example, month-by-month credit, 15th vs 16th joiners, new year, 2027 holiday weekends |
| Leave API (18) | Holiday weekend, weekend-only refused, overlap with each status, single shared day, DB guard, pending reserves balance, reject/cancel return days, two simultaneous requests for the last day, status table, manager scope |
| Access (12) | Employee opens or edits another record: 403; missing ID same 403; role escalation 422; deactivated session 401 with history kept; login rate limit |
| Attendance and dashboard (7) | Own-today rule, no future/weekend/holiday/pre-joining marks, "not marked" counted separately |
| Import (10) | Seed file clean, row-numbered errors, loops, merge, replace, flexible headers, round trip, missing columns left alone |
| AI without a key (21) | No-key 503, citation outside the section, invented section, exact "I don't know", cache, busy message, screening override, per-person limit |
| Grok provider (9) | xAI Responses API request shape (auth header, strict JSON schema with closed objects), reply parsing, Gemini-out-of-quota falls back to Grok, provider order, retry-after, bad key, resume screening |
| Real Gemini SDK (14) | The actual `google-genai` client against a local server that speaks Gemini's wire format: request shape (system prompt, JSON mode, schema, temperature 0), reply parsing, 429/503/504 handling, fallback to the next model, circuit breaker, the exact daily-quota reply Google sends, bad key, malformed reply, resume screening |

Last run: **118 passed** (Windows, Python 3.13, PostgreSQL 18).

## Security

- Sessions: random token in an HttpOnly, SameSite=Lax cookie (Secure when `COOKIE_SECURE=true`),
  stored only as a SHA-256 hash; no signing secret exists to leak. Passwords use Argon2.
- Server-side access checks on every request (above); input validated with Pydantic, clear messages.
- Rate limits: failed logins (8 per email and 30 per IP per 15 minutes) and the LLM endpoints.
- Headers: Content-Security-Policy (`default-src 'self'`, no inline scripts), X-Frame-Options DENY,
  nosniff, `Cache-Control: no-store` on the API. No CORS: one origin.
- SQL only through SQLAlchemy parameters. Uploads: size limits, PDF/XLSX checked by content.
- No secrets in the repo: `.env` is git-ignored from the first commit; keys go in the host's settings.
- CI actions are pinned to full commit SHAs.

Scans run on this code (24 Dec 2026):

| Tool | Result |
| --- | --- |
| gitleaks 8.30.1 (`gitleaks git .`) | No leaks in git history |
| osv-scanner 2.8.1 (both lockfiles) | One medium Pillow advisory (GHSA-rr9w-vmjp-9cg9, crafted-TIFF ImageMath crash). Not reachable: Pillow comes in through pdfplumber and the app never opens TIFFs or uses ImageMath. No fix released; recorded with an expiry in `osv-scanner.toml` |
| semgrep (python, typescript, react, owasp-top-ten, secrets packs, metrics off) | One finding (a constant `TRUNCATE` list in the demo reset command), fixed; now clean |

The in-memory rate limiter is right for one container; several instances would need a shared store.

## Deploying (Render + Neon)

**One click:** open <https://render.com/deploy?repo=https://github.com/ArnabZ-77/northwind-hrms>, sign in,
paste a Gemini key when asked (or leave it empty), and press Apply. [`render.yaml`](render.yaml) creates the web
service from the Dockerfile and a free Render Postgres, and connects them. Render's free database expires
after 30 days; for a longer-lived demo use Neon as below.

**By hand, with Neon:**


1. Create a free [Neon](https://neon.com) Postgres project and copy its connection string.
2. On [Render](https://render.com), create a Web Service from this repo using the Dockerfile, in a region near the database.
3. Set environment variables there (never in the repo): `DATABASE_URL` (the Neon URL; `postgres://`
   URLs are accepted), `GEMINI_API_KEY`, `COOKIE_SECURE=true`. Render sets `PORT`.
4. Health check path: `/health` (makes no database call).
5. The HR login is public, so someone may change the demo data. Reset it with the Render shell:
   `python -m app.reset_demo --yes`.

## Running without Docker (development)

Python 3.13 with [uv](https://docs.astral.sh/uv/), Node 24, and a PostgreSQL you can reach.

```bash
cd backend && uv sync && uv run python -m app.start      # API + built UI on :8000
cd frontend && npm ci && npm run dev                     # UI with hot reload on :5173, proxies /api
```

Set `DATABASE_URL` in `.env` at the repo root. `npm run build` writes the UI into `backend/static`.

## Project layout

```
backend/app/        main.py  auth.py  permissions.py  models.py  clock.py  ratelimit.py
                    leave/ employees/ attendance/ dashboard/ admin/ (Excel import) ai/ (llm.py is the only file that calls Gemini or Grok)
backend/alembic/    migration, including the overlap guard
backend/tests/      118 tests        backend/evals/  AI eval set and runner
frontend/src/       pages/ components/ api/ lib/
seed/               starting data    docs/  decisions.md  ai-log.md  note.md
```

See [`docs/note.md`](docs/note.md) for the one-page submission note and
[`docs/ai-log.md`](docs/ai-log.md) for every AI mistake caught while building this.
