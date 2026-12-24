"""Load the supplied seed files, but only into empty tables, so restarting the
app never duplicates data or overwrites what reviewers changed."""

import json
import logging
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin import importer, sheets
from app.ai.store import add_document
from app.config import get_settings
from app.models import Document, DocumentKind, Employee, Holiday

log = logging.getLogger("northwind.seed")


class SeedError(Exception):
    pass


def _count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


def _first(folder: Path, *patterns: str) -> list[Path]:
    found = []
    for p in patterns:
        found.extend(sorted(folder.glob(p)))
    return found


def seed_if_empty(db: Session, seed_dir: Path | None = None) -> list[str]:
    seed_dir = seed_dir or get_settings().seed_dir
    done = []
    if not seed_dir.exists():
        log.warning("Seed folder %s not found; skipping seed", seed_dir)
        return done
    titles_file = seed_dir / "titles.json"
    titles: dict[str, str] = json.loads(titles_file.read_text(encoding="utf-8")) if titles_file.exists() else {}

    if _count(db, Employee) == 0:
        files = _first(seed_dir, "employees*.xlsx", "employees*.csv")
        if not files:
            raise SeedError(f"No employees.xlsx in {seed_dir}")
        parsed = sheets.parse_employees(files[0].read_bytes(), files[0].name)
        plan = importer.plan_employee_import(db, parsed, "replace", False, None)
        if not plan.can_apply:
            lines = "\n".join(f"  row {e['row'] or '-'}: {e['message']}" for e in plan.errors)
            raise SeedError(f"{files[0].name} has errors, nothing was loaded:\n{lines}")
        for w in plan.warnings:
            log.info("%s row %s: %s", files[0].name, w["row"] or "-", w["message"])
        summary = importer.apply_employee_plan(db, plan, None)
        done.append(f"{summary['created']} employees from {files[0].name}")

    if _count(db, Holiday) == 0:
        for f in _first(seed_dir, "holidays*.xlsx", "holidays*.csv"):
            parsed = sheets.parse_holidays(f.read_bytes(), f.name)
            if parsed.errors:
                lines = "\n".join(f"  row {e.row}: {e.message}" for e in parsed.errors)
                raise SeedError(f"{f.name} has errors, nothing was loaded:\n{lines}")
            summary = importer.apply_holiday_import(db, parsed, None)
            done.append(f"{summary['total']} holidays from {f.name}")

    if _count(db, Document, Document.kind == DocumentKind.POLICY) == 0:
        for f in _first(seed_dir, "policy/*.pdf", "policy*.pdf")[:1]:
            add_document(db, DocumentKind.POLICY, f.name, f.read_bytes(), title=titles.get(f.name))
            done.append(f"policy {f.name}")
    if _count(db, Document, Document.kind == DocumentKind.JD) == 0:
        for f in _first(seed_dir, "job_description*.pdf", "jd/*.pdf")[:1]:
            add_document(db, DocumentKind.JD, f.name, f.read_bytes(), title=titles.get(f.name))
            done.append(f"job description {f.name}")
    if _count(db, Document, Document.kind == DocumentKind.RESUME) == 0:
        files = _first(seed_dir, "resumes/*.pdf")
        for f in files:
            add_document(db, DocumentKind.RESUME, f.name, f.read_bytes(), title=titles.get(f.name))
        if files:
            done.append(f"{len(files)} resumes")
    db.commit()
    return done
