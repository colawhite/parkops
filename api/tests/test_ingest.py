from pathlib import Path

import pytest

from app import db, ingest

POLICIES = Path(__file__).resolve().parents[2] / "data" / "policies"


def count_chunks() -> int:
    with db.connection() as conn:
        return conn.execute("SELECT count(*) AS n FROM chunks").fetchone()["n"]


@pytest.mark.db
def test_ingest_twice_creates_no_duplicates(clean_db):
    ingest.run(POLICIES)
    first = count_chunks()
    assert first > 0
    ingest.run(POLICIES)
    assert count_chunks() == first


@pytest.mark.db
def test_old_refund_policy_is_superseded(clean_db):
    ingest.run(POLICIES)
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT doc_id, bool_and(superseded) AS s FROM chunks"
            " WHERE doc_id IN ('refunds-2023', 'refunds-v3', 'ride-closure-v1') GROUP BY doc_id"
        ).fetchall()
    flags = {r["doc_id"]: r["s"] for r in rows}
    assert flags == {"refunds-2023": True, "refunds-v3": False, "ride-closure-v1": True}
