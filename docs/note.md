# Northwind HRMS: submission note

## Decisions where the brief was unclear

- **Joining month:** it counts if the person joins on or before the 15th. One cut-off for both leave
  types; sick leave for joiners is 8 × months left ÷ 12, rounded to the nearest day.
- **Balance as of today:** a request can only use days already credited, so casual leave booked for
  September in April can use only April's 4 days. In January most people therefore have 1 casual day;
  the screen explains this.
- **Year-end requests:** each day is charged to its own year, and January days are refused until
  January's credits exist.
- **Direct reports only:** a manager sees and decides leave for direct reports, not their reports'
  reports. HR admins decide anything except their own leave.

The full table is in the README; conflicts between the brief and the supplied files are in `docs/decisions.md`.

## AI tools used

- **Claude Code (Claude Opus 5.5):** wrote the code, tests, seed generator and docs from the
  implementation plan, ran the tests, drove a headless browser to check every screen, and ran the
  security scans (gitleaks, osv-scanner, semgrep).
- **Implementation plan** (written with an AI assistant before coding) set the stack, data model,
  leave formula and test list.
- **Design guidance** from the `frontend-design` (anthropics/skills) and Impeccable skill texts, read
  and applied by hand; shadcn/ui for components.
- **Gemini** inside the app, for the policy assistant and resume screening only: `gemini-3.8-flash` with
  `gemini-3.6-flash` and `gemini-3.5-flash` as fallbacks (3.8 was overloaded during testing), and Grok as an
  optional second provider. Measured: policy assistant 20/20, resume screening 57/60 cells.

## Two things the AI got wrong, and how they were caught

1. **It would have broken the "3+ years" check.** The first plan used pypdf, which put one resume's
   job dates far from its job titles and split words like "Engineer ing". Caught by printing and reading
   every extracted resume before writing any prompt; fixed by switching to pdfplumber.
2. **Its Excel import would have wiped data the file never mentioned.** A file without a Designation
   (or Status, or Manager) column was read as "blank", so an update would have cleared designations,
   reactivated people who had left and removed reporting lines. Caught by uploading a differently
   laid-out CSV through the real admin screen and reading the change list; fixed so missing columns
   keep the current value, with a regression test.

Gemini itself also got something wrong in the first real run: 4 of 7 correct answers named their section
"[S10]" instead of "S10", which the citation check would have turned into "I don't know"; now accepted
in that exact form only. More, with commits, in `docs/ai-log.md` and `backend/evals/results.md`.

## With one more week

- Tune the screening prompt on its 3 mismatches (policy assistant scored 20/20, screening 57/60) and grow the eval set.
- A team leave calendar for managers, and email notices for requests and decisions.
- Half-day leave, and attendance on holidays for people who worked them.
- Deploy to Render + Neon with a nightly demo reset, and move the rate limiter to the database.
- A larger AI test set, including scanned PDFs and resumes that try to instruct the model.
