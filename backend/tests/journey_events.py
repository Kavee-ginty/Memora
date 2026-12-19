"""Compare the isolated Android observer's v1 events with a single learner's run."""

from collections import Counter
from hashlib import sha256
from uuid import UUID

from sqlalchemy import Engine, text


def reconcile(engine: Engine, owner: UUID, lines: list[str]) -> dict[str, int]:
    """Fail on omissions, duplicates or unexpected events without exposing identifiers."""
    sources = {
        "material_submitted": "SELECT id FROM learning_updates WHERE user_id=:owner",
        "path_committed": "SELECT id FROM knowledge_commits WHERE user_id=:owner",
        "mission_started": "SELECT id FROM missions WHERE user_id=:owner AND started_at NOTNULL",
        "answer_acknowledged": "SELECT id FROM attempts WHERE user_id=:owner",
        "repair_offered": """
            SELECT a.id FROM attempts a JOIN mission_items i
            ON i.priority_snapshot->>'repair_for_item_id'=a.mission_item_id::text
            AND i.user_id=a.user_id WHERE a.user_id=:owner AND i.mission_type='repair'
        """,
        "mission_completed": """
            SELECT id FROM missions WHERE user_id=:owner AND completed_at IS NOT NULL
        """,
        "report_submitted": "SELECT id FROM question_reports WHERE user_id=:owner",
    }
    expected: Counter[str] = Counter()
    counts = {}
    with engine.connect() as conn:
        for name, sql in sources.items():
            ids = conn.scalars(text(sql), {"owner": owner}).all()
            counts[name] = len(ids)
            for resource_id in ids:
                digest = sha256(f"v1/{name}/{resource_id}".encode()).hexdigest()
                expected[f"v1 {name} {digest}"] += 1
    observed = Counter(lines)
    if not expected or expected != observed:
        raise ValueError(
            f"Event mismatch: missing={sum((expected - observed).values())}, "
            f"extra={sum((observed - expected).values())}"
        )
    return counts
