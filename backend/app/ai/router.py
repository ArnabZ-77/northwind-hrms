from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app import permissions, ratelimit
from app.ai import documents, llm, policy, screening
from app.deps import DB, CurrentUser
from app.errors import Forbidden
from app.models import Document, DocumentKind

router = APIRouter(prefix="/api/ai", tags=["ai"])


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=500)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if len(v.strip()) < 3:
            raise ValueError("Type a question of at least 3 characters")
        return v


class RequirementsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirements: list[str] = Field(min_length=1, max_length=25)


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resume_ids: list[int] | None = None


@router.get("/status")
def status(user: CurrentUser):
    enabled = llm.is_enabled()
    return {"enabled": enabled, "model": llm.model_name() if enabled else None,
            "message": None if enabled else llm.DISABLED_MESSAGE}


@router.post("/policy/ask")
def ask(body: AskIn, user: CurrentUser, db: DB):
    ratelimit.policy_questions.take(f"user:{user.id}", "You have asked a lot of questions in the last few minutes.")
    return policy.ask(db, user, body.question)


@router.get("/policy/document")
def policy_document(user: CurrentUser, db: DB):
    doc = policy.active_policy(db)
    return {
        "id": doc.id, "title": doc.title, "filename": doc.filename, "pages": doc.page_count,
        "sections": [{"id": s.id, "title": s.title,
                      "lines": [{"line": ln.n, "page": ln.page, "text": ln.text} for ln in s.lines]}
                     for s in documents.sections(doc.text)],
    }


@router.get("/screening")
def screening_grid(user: CurrentUser, db: DB):
    permissions.require_hr(user)
    return screening.grid(db)


@router.post("/screening/requirements/extract")
def extract_requirements(user: CurrentUser, db: DB):
    permissions.require_hr(user)
    ratelimit.screening_runs.take(f"user:{user.id}", "Too many AI screening runs in the last few minutes.")
    screening.extract_requirements(db, user)
    return screening.grid(db)


@router.put("/screening/requirements")
def save_requirements(body: RequirementsIn, user: CurrentUser, db: DB):
    permissions.require_hr(user)
    jd = screening.active_jd(db)
    existing = {r.text: r.source for r in screening.requirements(db, jd)}
    screening.save_requirements(db, jd, body.requirements, "HR" if set(body.requirements) - set(existing) else "AI")
    return screening.grid(db)


@router.post("/screening/run")
def run_screening(body: RunIn, user: CurrentUser, db: DB):
    permissions.require_hr(user)
    ratelimit.screening_runs.take(f"user:{user.id}", "Too many AI screening runs in the last few minutes.")
    result = screening.run(db, user, body.resume_ids)
    return {**result, "grid": screening.grid(db)}


@router.get("/documents/{document_id}/text")
def document_text(document_id: int, user: CurrentUser, db: DB):
    doc = db.get(Document, document_id)
    if doc is None or not doc.is_active or (doc.kind != DocumentKind.POLICY and not permissions.is_hr(user)):
        raise Forbidden()
    return {"id": doc.id, "kind": doc.kind, "title": doc.title, "filename": doc.filename,
            "lines": [{"line": ln.n, "page": ln.page, "text": ln.text, "heading": ln.heading}
                      for ln in documents.numbered_lines(doc.text)]}


@router.get("/documents/{document_id}/file")
def document_file(document_id: int, user: CurrentUser, db: DB):
    doc = db.get(Document, document_id)
    if doc is None or (doc.kind != DocumentKind.POLICY and not permissions.is_hr(user)):
        raise Forbidden()
    safe = "".join(c for c in doc.filename if c.isalnum() or c in "._-") or "document.pdf"
    return Response(doc.content, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{safe}"'})
