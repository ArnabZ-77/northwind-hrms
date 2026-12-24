"""Reset the demo: delete ALL data and reload the seed files.

    python -m app.reset_demo --yes

The HR demo login is public, so someone may change or delete things on the
live site; this puts it back to the starting state.
"""

import sys

from sqlalchemy import text

from app.db import session_factory
from app.seed import seed_if_empty

TABLES = ["sessions", "leave_days", "leave_requests", "attendance", "audit_log", "ai_runs",
          "screening_requirements", "documents", "holidays", "employees"]


def main() -> None:
    if "--yes" not in sys.argv:
        sys.exit("This deletes all data and reloads the seed files. Run again with --yes to confirm.")
    with session_factory()() as db:
        db.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
        db.commit()
        for item in seed_if_empty(db):
            print("Seeded", item)
    print("Demo data reset.")


if __name__ == "__main__":
    main()
