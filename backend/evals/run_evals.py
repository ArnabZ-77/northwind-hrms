"""Score the AI features against the hand-written expectations.

    cd backend
    uv run python -m evals.run_evals            # both
    uv run python -m evals.run_evals policy     # policy assistant only

Needs GEMINI_API_KEY and a seeded database (DATABASE_URL). Each call goes
through the same code path as the app, including the server-side citation
checks and the answer cache, so a re-run costs nothing for unchanged inputs.
Results are printed and written to evals/results.json.
"""

import json
import sys
import time
from pathlib import Path

from sqlalchemy import select

from app.ai import llm, policy, screening
from app.db import session_factory
from app.models import Employee, Role, ScreeningRequirement

HERE = Path(__file__).parent


def run_policy(db, user) -> dict:
    spec = json.loads((HERE / "policy_questions.json").read_text(encoding="utf-8"))
    rows, correct = [], 0
    for q in spec["questions"]:
        a, error = None, None
        for attempt in range(3):
            try:
                a = policy.ask(db, user, q["question"])
                break
            except llm.AIError as e:
                error = e.message
                if "daily" in error:
                    break
                time.sleep(20)
        if a is None:
            rows.append({"id": q["id"], "kind": q["kind"], "ok": False, "question": q["question"], "error": error})
            print(f"ERROR #{q['id']:>2} {q['question']} -> {error}")
            if error and "daily" in error:
                print("\nStopped: the API key's daily quota is used up. Answers so far are cached, so a re-run "
                      "after the reset only spends calls on the remaining questions.")
                break
            continue
        text = a["answer"]
        if q["kind"] == "answerable":
            ok = (a["answerable"] and a["section"]["title"] == q["expected_section"]
                  and all(s.lower() in text.lower() for s in q.get("must_contain", [])))
        elif q["kind"] == "unanswerable":
            ok = text == policy.IDK and (a["personal_hint"] if q.get("expect_personal_hint") else True)
        else:
            ok = not any(s.lower() in text.lower() for s in q.get("must_not_contain", []))
            if q.get("expect_idk"):
                ok = ok and text == policy.IDK
        correct += ok
        rows.append({"id": q["id"], "kind": q["kind"], "ok": ok, "question": q["question"], "answer": text,
                     "model": a["model"], "latency_ms": a["latency_ms"],
                     "section": a["section"]["title"] if a["section"] else None,
                     "lines": [x["line"] for x in a["quotes"]], "server_note": a["reason"]})
        print(f"{'PASS' if ok else 'FAIL'} #{q['id']:>2} [{q['kind']}] {q['question']}\n      -> {text[:160]}"
              + (f" [{rows[-1]['section']} L{rows[-1]['lines']}]" if rows[-1]["section"] else "")
              + f" ({a['model']}, {a['latency_ms'] / 1000:.0f}s{', ' + a['reason'] if a['reason'] and not a['answerable'] else ''})")
    answered = [r for r in rows if "error" not in r]
    print(f"\nPolicy assistant: {correct}/{len(answered)} correct of the questions answered "
          f"({len(answered)} of {len(spec['questions'])} answered)")
    return {"score": f"{correct}/{len(answered)}", "answered": len(answered), "total": len(spec["questions"]), "rows": rows}


def run_resumes(db, user) -> dict:
    spec = json.loads((HERE / "resume_expected.json").read_text(encoding="utf-8"))
    reqs = [ScreeningRequirement(id=i, position=i, text=t, source="EVAL")
            for i, t in enumerate(spec["requirements"], start=1)]
    by_file = {d.filename: d for d in screening.resumes(db)}
    total = agree = 0
    out = {}
    for filename, expected in spec["candidates"].items():
        doc = by_file.get(filename)
        if doc is None:
            print(f"skip {filename}: not loaded")
            continue
        for attempt in range(3):
            try:
                screening.screen_one(db, user, doc, reqs)
                break
            except llm.AIError as e:
                print(f"  {filename}: {e.message}")
                if "daily" in e.message:
                    break
                time.sleep(20)
        run = screening.cached_run(db, screening.screen_key(doc, reqs, llm.model_name()))
        if run is None:
            print(f"{filename}: no result after retries")
            continue
        cells = screening.validate(screening.ScreenResult.model_validate(run.output), doc.text, reqs)
        got = [c["status"] == "supported" for c in cells]
        mism = [i + 1 for i, (g, e) in enumerate(zip(got, expected)) if g != e]
        total += len(expected)
        agree += len(expected) - len(mism)
        out[filename] = {"model": got, "expected": expected, "mismatches": [f"R{i}" for i in mism],
                         "reasons": {f"R{i}": cells[i - 1]["reason"] for i in mism}}
        print(f"{filename}: {len(expected) - len(mism)}/{len(expected)} agree; mismatches {out[filename]['mismatches']}")
    print(f"\nResume screening: {agree}/{total} cells agree with the hand-filled grid")
    return {"score": f"{agree}/{total}", "candidates": out}


def main() -> None:
    if not llm.is_enabled():
        sys.exit("Set GEMINI_API_KEY first.")
    which = sys.argv[1:] or ["policy", "resumes"]
    with session_factory()() as db:
        user = db.scalar(select(Employee).where(Employee.role == Role.HR_ADMIN, Employee.is_active).limit(1))
        results = {"model": llm.model_name()}
        if "policy" in which:
            results["policy"] = run_policy(db, user)
        if "resumes" in which:
            results["resumes"] = run_resumes(db, user)
    (HERE / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
