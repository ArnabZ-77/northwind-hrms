"""Container entry point: python -m app.start

1. run database migrations, 2. load seed data if the tables are empty,
3. start the web server. A Python entry point instead of a shell script, so
Windows line endings can never break it."""

import logging
import sys
import time

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.config import BACKEND_DIR, get_settings
from app.db import get_engine, session_factory
from app.seed import SeedError, seed_if_empty

log = logging.getLogger("northwind.start")


def wait_for_database(attempts: int = 30) -> None:
    for i in range(1, attempts + 1):
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except Exception as e:
            log.warning("Database not ready (%s/%s): %s", i, attempts, type(e).__name__)
            time.sleep(2)
    sys.exit("Could not connect to the database. Check DATABASE_URL.")


def migrate() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    wait_for_database()
    migrate()
    with session_factory()() as db:
        try:
            for item in seed_if_empty(db):
                log.info("Seeded %s", item)
        except SeedError as e:
            sys.exit(f"Seed data problem:\n{e}")
    log.info("AI features: %s", f"on ({settings.gemini_model})" if settings.gemini_api_key else "off (no API key)")
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, proxy_headers=True,
                forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
