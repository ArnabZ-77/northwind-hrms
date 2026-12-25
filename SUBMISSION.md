# Submission: Northwind HRMS (AI-Powered HRMS Portal, Round 1)

| Brief item (section 7) | Where |
| --- | --- |
| 1. GitHub repo link | https://github.com/ArnabZ-77/northwind-hrms |
| 2. Live URL, or setup in three commands or fewer | Live: https://northwind-hrms-jxy7.onrender.com (first visit after idle takes about a minute). Setup: `git clone https://github.com/ArnabZ-77/northwind-hrms`, `cd northwind-hrms`, `docker compose up --build`, then open http://localhost:8000 |
| 3. Demo logins for all three roles | Below; also one-click on the login page |
| 4. 5-minute screen recording | https://youtu.be/N8TgwdUbGlc (4 min 30 s, narrated and captioned) |
| 5. One-page note | [`docs/note.md`](docs/note.md) (PDF copy sent with the submission) |

## Demo logins

All seeded accounts use the password `Northwind@123`.

| Role | Email | Notes |
| --- | --- | --- |
| HR admin | `priya.sharma@northwindlabs.example` | Full access, Data import, Resume screening |
| Manager | `vikram.iyer@northwindlabs.example` | Decides leave for his 12 direct reports only |
| Employee | `aditya.kumar@northwindlabs.example` | Reports to Vikram Iyer |

## Before you test

- **Today's date matters.** Leave rules use today's date in India. The supplied holiday list covers 2027,
  and 2027 leave cannot be taken before 2027 credits exist; in January most people have 1 casual day and
  8 sick days, which is correct. To try 2027 flows earlier, set `HRMS_TODAY=2027-04-01` in `.env`.
- **The AI is optional.** Without `GEMINI_API_KEY` (or `XAI_API_KEY` for Grok) the AI pages say
  "AI features are off" and everything else works.

## Results

| What | Result |
| --- | --- |
| Automated tests | 120, run against real PostgreSQL in GitHub Actions on every push |
| Policy assistant | 20 of 20 on a 20-question set (12 answerable, 6 not in the policy, 2 injection attempts) |
| Resume screening | 57 of 60 cells agree with a grid filled in by hand before the model ran |
| Docker | Built and run from a fresh clone; data survives `docker compose down` and `up` |
| Security scans | gitleaks (history), osv-scanner (dependencies), semgrep: clean or reviewed |

Details: [README](README.md), [decisions](docs/decisions.md), [AI log](docs/ai-log.md),
[AI evaluation](backend/evals/results.md).
