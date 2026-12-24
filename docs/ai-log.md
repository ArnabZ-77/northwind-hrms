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

Not measured yet: no key was available during the build. Run `uv run python -m evals.run_evals`
in `backend/`, then record each failed policy question and each resume-grid mismatch here
(question, what Gemini said, which check caught it, whether the server check overrode it).
