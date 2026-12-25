# AI log

Every time an AI tool got something wrong while building or running this app: what it did, how it
was caught, and what fixed it. Entries 1–11 are from building the app with Claude Code (Claude
Opus 5.5). Gemini's own mistakes go in the second table once the eval set has been run with a key.

## While building (Claude Code)

| # | What the AI got wrong | How it was caught | Fix |
| --- | --- | --- | --- |
| 1 | In the employee update endpoint it turned every `None` into `""`, so clearing someone's manager would have written `manager_id = ""` instead of NULL. | Reading the diff before running anything. | Only text fields get `""`; `manager_id` keeps `None` ([`employees/router.py`](../backend/app/employees/router.py)). |
| 2 | Declared a Pydantic field `date: date \| None` inside the attendance model. The field name shadowed the type, so the module crashed on import (`NoneType \| NoneType`). | The first app import failed. | Type alias `Day = date` ([`attendance/router.py`](../backend/app/attendance/router.py)). |
| 3 | Wrote a Content-Security-Policy without `font-src`, which silently blocked a `data:` font inlined by the shadcn stylesheet. Every page logged CSP errors. | Console errors captured while screenshotting each page in a headless browser. | Added `font-src 'self' data:` (and `object-src`, `base-uri`, `form-action`) in [`main.py`](../backend/app/main.py). |
| 4 | Wrote a test assertion `balance(emp) \| {} == balance(emp)`, which is meaningless (operator precedence makes it `dict \| bool`). | Re-reading the test before the first run. | Replaced with the intended `balance(emp)["used"] == 3`. |
| 5 | Planned to extract resume text with pypdf. Its default mode put Mary Reavis's job dates far away from her job titles (two-column layout), and its layout mode split words ("Engineer   ing", "5   + years"), which would have broken the "3+ years" check. | Printing and reading every extracted resume before writing the prompt. | pdfplumber as the main extractor, pypdf as fallback ([`ai/documents.py`](../backend/app/ai/documents.py)). |
| 6 | Started a background `npm install` and then ran `shadcn init` while it was still going. The two installs raced and React Query and React Router disappeared from `package.json`. | Read `package.json` after the scaffold and saw them missing; also checked the unexpected new `cn` dependency (it is shadcn's own package, no install scripts). | Reinstalled the two packages; never run two installs at once. |
| 7 | Set the policy section splitter to guess headings from capitalisation, which would have missed "Personal leave" (lowercase second word) and merged it into the previous section. | Checked the PDF's fonts: headings are Semibold. | Headings come from font weight or size, with the text heuristic only as a fallback; test asserts all 15 sections. |
| 8 | Wrote per-area test counts into the README from memory (14 access tests, 19 leave API tests). | Ran `pytest --collect-only` and counted per file: 12 and 18. | Corrected the README; totals now come from the collector. |
| 9 | The implementation plan's worked example "Thu 24 to Mon 28 Dec 2026, 25 Dec a holiday = 2 days" does not hold for the supplied data, because the holiday list covers 2027 only. | Previewing that range in the app showed 3 charged days and the "no holiday list for 2026" warning. | Kept the rule (tested with the holiday injected) and documented the data gap in the README instead of adding an unsupplied 2026 holiday. |
| 10 | The Excel importer treated a column that was missing from the file as "blank", so an update file without a Designation column would have wiped everyone's designation, one without Status would have reactivated deactivated people, and one without a Manager column would have cleared every reporting line. | Uploading a differently laid-out CSV through the real admin screen and reading the change list ("designation: HR Manager to" nothing). | Missing columns now keep the current value, with a warning naming them; regression test `test_merge_never_changes_fields_whose_column_is_missing`. |
| 11 | Built the screening page so requirements could only be created by the AI, leaving HR with no way to type them in when the key is missing, although typing them involves no AI. | Looking at the screening page with AI off during the recheck against the brief. | "Type them in" button; only extraction and screening are disabled without a key. |

## While running (Gemini)

From the first real run on 24 Dec 2026 (details in [`backend/evals/results.md`](../backend/evals/results.md)).

| # | What Gemini got wrong | How it was caught | Fix |
| --- | --- | --- | --- |
| G1 | 4 of 7 correct answers named their section `"[S10]"` instead of `"S10"`. The exact-match citation check would have shown these correct, well-cited answers as "I don't know". | Printing the raw model output (`ai_runs.output`) during the first real calls. | Accept `S10`, `[S10]`, `Section 10` only; still refuse titles, bare numbers and unknown sections (tests added). |
| G2 | The configured model, gemini-3.8-flash, was not usable: 503 "high demand" and 504 after about 45 s on most calls (gemini-3.7-flash too). | The first real call failed; a probe of every model on the key showed 3.6 and 3.5 answering correctly. | Model fallback chain, circuit breaker, timeout 45 s. |
| G3 | Not a model error but the same effect: the free tier's 20 requests per day per model ran out mid-evaluation, and the app kept waiting and retrying for a reset 17 hours away. | Reading the `QuotaFailure` detail in Google's 429 reply. | Daily-quota replies skip the model until the reset and answer at once with a clear message; README recommends a billed key. |
| G4 | Resume screening, 3 of 60 cells differ from the hand grid: too strict on NC State R11 (missed that Cordova is a JavaScript framework), too lenient on Portland R12 (counted mentoring high-school students as mentoring engineers), defensible on John Johnson R5. | Comparing with `resume_expected.json`, filled in before the run. | Not overridden: the server only overrides support without a quoted line. Next step is a prompt tweak and more examples. |
| G5 | A valid Grok key on an xAI team without credits returned 403, which the app first reported as "rejected the API key". | Reading xAI's raw reply (`permission-denied`, no credits). | Show xAI's reason and fall through to the next model. |
| 12 | (Claude Code) The first version of the retry logic waited 30 s on a rate-limited model even when another model could answer immediately. | Watching the eval log during the real run. | A rate-limited model is skipped straight away when a fallback exists. |
