"""HTTP-layer tests for the supervisor decision flow (db is patched, no Postgres needed)."""

from datetime import UTC, datetime

import pytest

from app import db

BODY = {"decision": "approve", "idempotency_key": "abcdefgh1"}


def _row(**kw):
    base = {
        "id": 1,
        "booking_id": "B102",
        "amount_cents": 1500,
        "reason": "ride closed",
        "citations": ["ride-closure-v2"],
        "status": "approved",
        "created_by": "ava.staff",
        "decided_by": "mira.super",
        "created_at": datetime.now(UTC),
    }
    return base | kw


def test_staff_cannot_decide(client, staff_headers):
    r = client.post("/proposals/1/decision", json=BODY, headers=staff_headers)
    assert r.status_code == 403


def test_supervisor_approves(client, supervisor_headers, monkeypatch):
    monkeypatch.setattr(db, "decide_proposal", lambda *a: _row())
    r = client.post("/proposals/1/decision", json=BODY, headers=supervisor_headers)
    assert r.status_code == 200 and r.json()["status"] == "approved"


def test_edit_requires_amount(client, supervisor_headers):
    body = BODY | {"decision": "edit"}
    r = client.post("/proposals/1/decision", json=body, headers=supervisor_headers)
    assert r.status_code == 422


@pytest.mark.parametrize(
    ("exc", "code"),
    [(db.ProposalNotFound, 404), (db.SelfApproval, 403), (db.AlreadyDecided, 409)],
)
def test_business_errors_map_to_http(client, supervisor_headers, monkeypatch, exc, code):
    def boom(*a):
        raise exc("nope")

    monkeypatch.setattr(db, "decide_proposal", boom)
    r = client.post("/proposals/1/decision", json=BODY, headers=supervisor_headers)
    assert r.status_code == code


def test_list_is_supervisor_only(client, staff_headers):
    assert client.get("/proposals", headers=staff_headers).status_code == 403
