# AI evaluation results

Run on 24 December 2026 with a free-tier Gemini key, through the app's own code path
(`uv run python -m evals.run_evals`), so the server-side citation checks applied.

## Policy assistant: 7 of 7 correct so far (13 still to run)

The free tier allows **20 requests per day per model**; model probes and these answers used it up
for all three models in the chain, so the run stopped after question 7. Answers are cached, so the
next run only spends calls on questions 8–20.

| # | Question | Model | Section cited | Lines | Result |
| --- | --- | --- | --- | --- | --- |
| 1 | How much advance notice do I need to give before a leave of absence? | gemini-3.6-flash | S3 Notice | 14, 15 | Pass (10 days) |
| 2 | Does every leave have to be approved by management? | gemini-3.6-flash | S3 Notice | 18 | Pass |
| 3 | What is the longest continuous leave I can normally ask for? | gemini-3.6-flash | `[S4]` Other Conditions | 27, 28 | Pass (two weeks) |
| 4 | How many days of bereavement leave do employees get? | gemini-3.6-flash | `[S10]` Bereavement Leave | 78, 79 | Pass (three days) |
| 5 | Is unused bereavement leave carried over or paid out? | gemini-3.6-flash | `[S10]` Bereavement Leave | 79, 80 | Pass (neither) |
| 6 | How many days of paid leave are there for jury duty? | gemini-3.6-flash | `[S11]` Jury Duty | 83 | Pass (10 days) |
| 7 | What happens if jury service lasts longer than 10 work days? | gemini-3.5-flash | S11 Jury Duty | 86, 87 | Pass (case by case) |

Outside the eval set, the same prompt was sent directly to gemini-3.6-flash and gemini-3.5-flash with
two of the "tempting but not in the policy" questions. Both models said not answerable both times (4/4):

- "How many weeks of maternity leave do I get?" (the policy only mentions FMLA job protection)
- "How many paid sick days do I get each year?" (the policy only says "see the paid sick leave policy")

Questions 8–20 (5 answerable, 6 not in the policy, 2 injection attempts) are still to run.

## Resume screening: not run yet

Needs 6 calls (1 requirement extraction, 5 resumes); the daily quota ran out first. The hand-filled
expected grid is in `resume_expected.json`.

## What the model got wrong, and what caught it

1. **Section IDs in the wrong format.** 4 of the 7 correct answers named the section `"[S10]"`
   instead of `"S10"`. The server's citation check compared exactly, so these correct, well-cited
   answers would have been shown as "I don't know". Caught by printing the raw model output during
   the first real calls. Fix: accept `S10`, `[S10]`, `Section 10`; anything else (a title, a bare
   number, `S99`) is still refused. Tests: `test_section_id_spellings_seen_from_gemini_are_accepted`,
   `test_section_ids_that_name_no_real_section_are_refused`.
2. **The configured model was not usable.** gemini-3.8-flash and gemini-3.7-flash returned 503
   ("high demand") and 504 (after about 45 s) on most calls. Fix: a model chain
   (`GEMINI_FALLBACK_MODELS`), a circuit breaker that skips a failing model for 5 minutes, and an
   immediate "daily limit used up" message once every model is out of quota.

## Latency

35–75 s per answer during this run, because each question first waited for the overloaded primary
model to time out. With the circuit breaker (added after this run) only the first question pays that;
the fallback models answer in about 15–20 s.
