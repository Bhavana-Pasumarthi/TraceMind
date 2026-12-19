"""Small, offline knowledge index backed by the existing pgvector columns."""

import hashlib
import math
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import HistoricalIncident, Runbook

TOKEN_RE = re.compile(r"[a-z0-9_]+")
EMBEDDING_DIM = 1536
KNOWLEDGE_DIR = Path(__file__).resolve().parents[1] / "knowledge_base"
# Remediation actions a document can be tagged with. Must match the remediation
# catalog (a test enforces this); tags are stored, never inferred from the text.
FAILURE_CLASSES = frozenset({
    "restore_auth_config",
    "increase_db_pool_size",
    "clear_payment_latency",
})
FAILURE_CLASS_RE = re.compile(r"<!--\s*failure_class:\s*([a-z_]+)\s*-->")


def parse_failure_class(content: str) -> str | None:
    """Read the explicit ``<!-- failure_class: ... -->`` tag from a document."""
    match = FAILURE_CLASS_RE.search(content)
    if match and match.group(1) in FAILURE_CLASSES:
        return match.group(1)
    return None


def failure_classes(tag: str | None) -> list[str]:
    return [tag] if tag in FAILURE_CLASSES else []


def embed_text(text: str) -> list[float]:
    """Deterministic feature-hash embedding; no API key or network required.

    This deliberately favors reproducibility and offline operation over the
    semantic quality of a learned embedding model. The vector interface allows
    swapping in a configured model later without changing the storage schema.
    """
    vector = [0.0] * EMBEDDING_DIM
    tokens = TOKEN_RE.findall(text.lower())
    features = tokens + [f"{left}_{right}" for left, right in zip(tokens, tokens[1:], strict=False)]
    for feature in features:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "big") % EMBEDDING_DIM
        vector[index] += 1.0 if digest[4] & 1 else -1.0
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector] if norm else vector


def seed_runbooks(db: Session) -> int:
    """Upsert the checked-in operator guides and their vectors."""
    count = 0
    for path in sorted(KNOWLEDGE_DIR.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        title = content.splitlines()[0].removeprefix("# ").strip()[:300]
        row = db.scalar(select(Runbook).where(Runbook.title == title))
        if row is None:
            row = Runbook(title=title, content_md=content)
            db.add(row)
        row.content_md = content
        row.failure_class = parse_failure_class(content)
        row.embedding = embed_text(f"{title}\n{content}")
        count += 1
    db.commit()
    return count


def retrieve_documents(db: Session, query: str, limit: int = 4) -> list[dict]:
    """Retrieve the closest runbooks and historical incidents via pgvector."""
    vector = embed_text(query)
    candidates: list[dict] = []
    runbook_distance = Runbook.embedding.cosine_distance(vector).label("distance")
    for row, distance in db.execute(
        select(Runbook, runbook_distance)
        .where(Runbook.embedding.is_not(None))
        .order_by(runbook_distance, Runbook.id)
        .limit(limit)
    ):
        candidates.append({
            "source_type": "runbook",
            "source_ref_id": row.id,
            "title": row.title,
            "content": row.content_md,
            "failure_classes": failure_classes(row.failure_class),
            "score": max(0.0, 1.0 - float(distance)),
        })

    history_distance = HistoricalIncident.embedding.cosine_distance(vector).label("distance")
    for row, distance in db.execute(
        select(HistoricalIncident, history_distance)
        .where(HistoricalIncident.embedding.is_not(None))
        .order_by(history_distance, HistoricalIncident.id)
        .limit(limit)
    ):
        candidates.append({
            "source_type": "historical_incident",
            "source_ref_id": row.id,
            "title": row.title,
            "content": (
                f"Symptoms: {row.symptoms}\nRoot cause: {row.root_cause}\n"
                f"Resolution: {row.resolution}"
            ),
            "failure_classes": failure_classes(row.failure_class),
            "score": max(0.0, 1.0 - float(distance)),
        })

    return sorted(candidates, key=lambda item: item["score"], reverse=True)[:limit]
