from pathlib import Path

import pytest

from app import db, ingest
from app.audit import mask_name
from tests.conftest import text_block, tool_block

POLICIES = Path(__file__).resolve().parents[2] / "data" / "policies"


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] in {"ok", "degraded"}
    assert {"db", "ollama"} <= set(r.json())


def test_auth_required(client):
    assert client.get("/me").status_code == 401


def test_staff_cannot_list_proposals(client, staff_headers):
    assert client.get("/proposals", headers=staff_headers).status_code == 403


def test_chat_rejects_oversized_input(client, staff_headers):
    r = client.post("/chat", json={"message": "x" * 5000}, headers=staff_headers)
    assert r.status_code == 422


def test_mask_name():
    assert mask_name("Priya Okafor") == "P**** O*****"


def _booking(booking_id="B102", amount=21900):
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO bookings (id, guest_name, visit_date, amount_cents, status)"
            " VALUES (%s, 'Test Guest', '2026-07-01', %s, 'confirmed') ON CONFLICT DO NOTHING",
            (booking_id, amount),
        )


@pytest.mark.db
def test_get_booking(clean_db, client, staff_headers):
    _booking()
    r = client.get("/bookings/B102", headers=staff_headers)
    assert r.status_code == 200 and r.json()["amount_cents"] == 21900
    assert client.get("/bookings/NOPE", headers=staff_headers).status_code == 404


@pytest.mark.db
def test_chat_end_to_end_creates_pending_proposal(
    clean_db, client, staff_headers, supervisor_headers, fake_llm
):
    _booking()
    ingest.run(POLICIES)
    fake_llm(
        [tool_block("t1", "get_booking", booking_id="B102")],
        [tool_block("t2", "search_policies", query="ride closed all day compensation")],
        [
            tool_block(
                "t3",
                "propose_compensation",
                booking_id="B102",
                amount_cents=2500,
                reason="Ride closed all day",
                citations=["ride-closure-v2"],
            )
        ],
        [text_block("I proposed $25.00; a supervisor must approve. [doc:ride-closure-v2]")],
    )
    r = client.post(
        "/chat",
        json={"message": "Ride closed all day", "booking_id": "B102"},
        headers=staff_headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["proposal_id"] and body["citations"] == [
        {"doc_id": "ride-closure-v2", "heading": None}
    ]
    # traces: 4 model calls and 3 tool calls under one request id
    with db.connection() as conn:
        steps = [
            x["step"]
            for x in conn.execute(
                "SELECT step FROM traces WHERE request_id = %s ORDER BY id", (body["request_id"],)
            ).fetchall()
        ]
    assert steps.count("model_call") == 4 and steps.count("tool_call") == 3
    # the proposal is visible to supervisors, still pending
    pending = client.get("/proposals", headers=supervisor_headers).json()
    assert [p["id"] for p in pending] == [body["proposal_id"]]
    assert pending[0]["status"] == "pending"
    # metrics see it
    m = client.get("/metrics", headers=supervisor_headers).json()
    assert m["requests"] == 1 and m["proposals"]["pending"] == 1


def _make_proposal(created_by="ava.staff", amount=2500):
    _booking()
    return db.create_proposal("B102", amount, "test", ["ride-closure-v2"], created_by)


DECIDE = {"decision": "approve", "idempotency_key": "abcdefgh1"}


@pytest.mark.db
def test_supervisor_cannot_approve_own_proposal(clean_db, client, supervisor_headers):
    pid = _make_proposal(created_by="mira.super")
    r = client.post(f"/proposals/{pid}/decision", json=DECIDE, headers=supervisor_headers)
    assert r.status_code == 403


@pytest.mark.db
def test_double_approval_is_rejected_and_audited_once(clean_db, client, supervisor_headers):
    pid = _make_proposal()
    first = client.post(f"/proposals/{pid}/decision", json=DECIDE, headers=supervisor_headers)
    second = client.post(f"/proposals/{pid}/decision", json=DECIDE, headers=supervisor_headers)
    assert (first.status_code, second.status_code) == (200, 409)
    with db.connection() as conn:
        n = conn.execute(
            "SELECT count(*) AS n FROM audit_log WHERE action = 'proposal_approve'"
        ).fetchone()["n"]
    assert n == 1


@pytest.mark.db
def test_edit_changes_amount_and_approves(clean_db, client, supervisor_headers):
    pid = _make_proposal(amount=2500)
    body = DECIDE | {"decision": "edit", "amount_cents": 1000}
    r = client.post(f"/proposals/{pid}/decision", json=body, headers=supervisor_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "approved" and r.json()["amount_cents"] == 1000


@pytest.mark.db
def test_unknown_proposal_is_404(clean_db, client, supervisor_headers):
    r = client.post("/proposals/999/decision", json=DECIDE, headers=supervisor_headers)
    assert r.status_code == 404


@pytest.mark.db
def test_feedback_roundtrip(clean_db, client, staff_headers):
    rid = "00000000-0000-0000-0000-000000000001"
    r = client.post("/feedback", json={"request_id": rid, "rating": -1}, headers=staff_headers)
    assert r.status_code == 201
    bad = client.post("/feedback", json={"request_id": "x", "rating": 1}, headers=staff_headers)
    assert bad.status_code == 422


@pytest.mark.db
def test_policy_endpoint_is_role_filtered(clean_db, client, staff_headers, supervisor_headers):
    ingest.run(POLICIES)
    assert client.get("/policies/ride-closure-v2", headers=staff_headers).status_code == 200
    hr = "/policies/staff-hr-compensation-limits"
    assert client.get(hr, headers=staff_headers).status_code == 404
    assert client.get(hr, headers=supervisor_headers).status_code == 200


@pytest.mark.db
def test_audit_log_is_append_only(clean_db):
    db.write_audit("tester", "something", "x", {})
    with pytest.raises(Exception, match="append-only"), db.connection() as conn:
        conn.execute("UPDATE audit_log SET action = 'edited'")
