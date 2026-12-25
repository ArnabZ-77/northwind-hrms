# Decisions

The leave-rule decisions are in the README table. This file records the other choices and the
conflicts between the brief, the implementation plan and the supplied files. Order of precedence:
the brief, then the files, then the plan.

## Conflicts found

| Conflict | Resolution |
| --- | --- |
| The brief says the files are attached; only the assessment PDF was available. | Stand-ins in `seed/` (see `seed/SOURCES.md`); HR can replace every one of them from Data import without a redeploy. |
| The policy (DMEC sample) uses PTO and vacation leave; the brief uses casual and sick leave. | The leave module follows the brief exactly. The assistant answers only from the policy, so casual-leave questions get "I don't know". |
| The policy refers to other policies ("see the paid sick leave policy") for details. | The prompt treats a reference to another policy as not an answer. |
| The holiday file covers 2027 only. | 2026 dates skip weekends only and show a warning. 2027 leave cannot be booked before 2027 credits exist (1 Jan). |
| The plan pins Python 3.13; the machine had 3.12. | uv installs 3.13 for the project; the Docker image uses `python:3.13-slim`. |
| The plan's Render region note assumes a live deployment. | Not deployed from this machine (needs the owner's accounts); steps are in the README. |

## Other choices

- **Roles vs reporting lines.** Only people with the role Manager or HR admin can have reports. The
  import and the edit form both refuse a manager whose role is Employee, and demoting a manager who
  still has reports is refused. This keeps "who decides this leave" unambiguous.
- **Attendance on non-working days.** Refused for weekends, holidays and approved-leave days, for
  everyone including HR. To record work on a leave day, cancel the leave first.
- **Excel import is all-or-nothing.** Any error means nothing is saved. Partial imports of an org
  chart create broken reporting lines that are hard to spot afterwards.
- **Replace mode deletes leave and attendance.** Loading a different company's file into the old
  history would attach old leave to new people with recycled IDs.
- **A blank phone cell in an import never wipes a number the person typed in themselves.**
- **Documents live in Postgres.** The free hosting disk is wiped on restart.
- **Demo date override (`HRMS_TODAY`).** Lets reviewers see 2027 behaviour before 2027. It changes
  only the business date used by the rules, never timestamps.
- **A second AI provider (Grok).** Gemini's free tier ran out mid-testing (20 requests per day per
  model, shared by every key in the project). Grok sits in the same model chain, so the assistant keeps
  working when one provider is out; the citation checks are the same whichever model answers.
- **No vector database.** The policy is 4 pages; sending all of it removes retrieval as a failure
  mode. Reconsider above about 30 pages.
- **Rate limiter in memory.** Correct for one container; a second instance needs a shared store.
