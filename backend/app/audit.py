from sqlalchemy.orm import Session

from app.models import AuditLog


def record(db: Session, actor_id: int | None, action: str, entity: str, entity_id: int | None,
           before: dict | None = None, after: dict | None = None) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, entity=entity, entity_id=entity_id,
                    before=before, after=after))
