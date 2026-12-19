"""Index the checked-in TraceMind runbooks into PostgreSQL + pgvector."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import SessionLocal
from app.services.knowledge import seed_runbooks

if __name__ == "__main__":
    with SessionLocal() as session:
        print({"runbooks_indexed": seed_runbooks(session)})
