"""Retrieval against a real Postgres with fake (hashed bag-of-words) embeddings."""

from pathlib import Path

import pytest

from app import ingest, retrieval

POLICIES = Path(__file__).resolve().parents[2] / "data" / "policies"


@pytest.fixture
def ingested(clean_db):
    ingest.run(POLICIES)


@pytest.mark.db
@pytest.mark.parametrize("mode", ["hybrid", "vector"])
def test_superseded_docs_never_returned(ingested, mode):
    hits = retrieval.search("Can I refund a ticket for tomorrow?", "staff", mode=mode)
    ids = {h.doc_id for h in hits}
    assert "refunds-v3" in ids
    assert not ids & {"refunds-2023", "ride-closure-v1"}


@pytest.mark.db
@pytest.mark.parametrize("mode", ["hybrid", "vector"])
def test_staff_never_sees_supervisor_only_docs(ingested, mode):
    q = "supervisor compensation authority limits"
    staff = {h.doc_id for h in retrieval.search(q, "staff", mode=mode)}
    boss = {h.doc_id for h in retrieval.search(q, "supervisor", mode=mode)}
    assert "staff-hr-compensation-limits" not in staff
    assert "staff-hr-compensation-limits" in boss


@pytest.mark.db
def test_hits_carry_doc_id_and_heading(ingested):
    hit = retrieval.search("ride closed all day", "staff")[0]
    assert hit.doc_id and hit.heading and hit.body and hit.score > 0
