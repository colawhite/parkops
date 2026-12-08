"""Agent loop tests. No model, database or Ollama needed.

run_agent calls the model as `llm.chat(...)` and the database as `db.write_trace(...)` /
`db.write_audit(...)` (through the modules, not `from .db import write_trace`), so these
tests can swap them for fakes.
"""

from types import SimpleNamespace

import pytest

from app import agent, db, llm, retrieval
from app.agent import StepLimitReached, run_agent
from app.auth import User

USER = User("ava.staff", "staff")


def text(s):
    return SimpleNamespace(type="text", text=s)


def tool(id, name, **inp):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=inp)


def turn(*blocks, stop=None):
    """One scripted model reply. stop defaults to tool_use if it has tool blocks, else end_turn."""
    if stop is None:
        stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
    return llm.ChatResult(list(blocks), stop, "fake-model", 100, 20, 0, 5)


@pytest.fixture
def world(monkeypatch):
    """Fake model (scripted replies), fake database, fake search."""
    w = SimpleNamespace(script=[], calls=[], traces=[], audit=[], proposals=[])

    def fake_chat(messages, **kw):
        w.calls.append([dict(m) for m in messages])  # snapshot of what the model was sent
        if not w.script:
            raise AssertionError("model called more times than scripted")
        return w.script.pop(0) if len(w.script) > 1 or not w.repeat else w.script[0]

    w.repeat = False
    monkeypatch.setattr(llm, "chat", fake_chat)
    monkeypatch.setattr(db, "write_trace", lambda *a, **k: w.traces.append(a))
    monkeypatch.setattr(db, "write_audit", lambda *a, **k: w.audit.append(a))
    bookings = {
        "B102": {
            "id": "B102",
            "guest_name": "Priya Okafor",
            "visit_date": "2026-07-01",
            "amount_cents": 21900,
            "status": "confirmed",
        }
    }
    monkeypatch.setattr(db, "get_booking", lambda bid: bookings.get(bid))

    def create(booking_id, amount_cents, reason, citations, created_by):
        w.proposals.append((booking_id, amount_cents))
        return len(w.proposals)

    monkeypatch.setattr(db, "create_proposal", create)
    hit = retrieval.Hit(
        "ride-closure-v2", "Full-day closures", "Credit up to 25%, max $25.00.", 0.9
    )
    monkeypatch.setattr(retrieval, "search", lambda q, role: [hit])
    return w


def last_user_content(call):
    return [m for m in call if m["role"] == "user"][-1]["content"]


def test_search_then_cited_answer(world):
    world.script = [
        turn(tool("t1", "search_policies", query="closed all day")),
        turn(text("Offer up to $25.00 [doc:ride-closure-v2]. Supervisor approval is required.")),
    ]
    res = run_agent("Ride closed all day", USER, "req-1")
    assert res.citations == ["ride-closure-v2"]
    assert not res.escalated and not res.policy_silent
    assert res.prompt_version == "system_v1"
    # the second model call saw the search result, tied to the request by id
    result = last_user_content(world.calls[1])[0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "t1"
    assert "ride-closure-v2" in result["content"] and result["is_error"] is False


def test_assistant_turn_is_kept_in_the_conversation(world):
    first = turn(tool("t1", "search_policies", query="closed all day"))
    world.script = [first, turn(text("Done [doc:ride-closure-v2]"))]
    run_agent("q", USER, "req-1")
    assistant = [m for m in world.calls[1] if m["role"] == "assistant"][0]
    assert assistant["content"] == first.content  # whole turn, unchanged


def test_bad_tool_arguments_are_reported_not_raised(world):
    world.script = [turn(tool("t1", "get_booking", booking_id="banana")), turn(text("Sorry."))]
    run_agent("q", USER, "req-1")
    result = last_user_content(world.calls[1])[0]
    assert result["is_error"] is True and result["content"].startswith("Tool error")


def test_unknown_tool_name_is_reported_not_raised(world):
    world.script = [turn(tool("t1", "issue_refund", amount=999)), turn(text("Sorry."))]
    run_agent("q", USER, "req-1")
    result = last_user_content(world.calls[1])[0]
    assert result["is_error"] is True and "issue_refund" in result["content"]


def test_all_results_of_one_turn_go_back_in_one_user_message(world):
    world.script = [
        turn(
            tool("a", "get_booking", booking_id="B102"), tool("b", "get_booking", booking_id="B999")
        ),
        turn(text("ok")),
    ]
    run_agent("q", USER, "req-1")
    sent = last_user_content(world.calls[1])
    assert [r["tool_use_id"] for r in sent] == ["a", "b"]
    assert (
        sum(1 for m in world.calls[1] if m["role"] == "user") == 2
    )  # question + one results message


def test_citation_the_model_never_retrieved_fails_closed(world):
    world.script = [turn(text("You can refund everything [doc:made-up-policy]."))]
    res = run_agent("q", USER, "req-1")
    assert res.escalated and res.citations == []
    assert "made-up-policy" not in res.answer
    assert any(a[1] == "citation_check_failed" for a in world.audit)


def test_proposal_id_is_returned(world):
    world.script = [
        turn(tool("t1", "search_policies", query="closed all day")),
        turn(
            tool(
                "t2",
                "propose_compensation",
                booking_id="B102",
                amount_cents=2500,
                reason="Ride closed all day",
                citations=["ride-closure-v2"],
            )
        ),
        turn(text("Proposed $25.00 [doc:ride-closure-v2]; supervisor approval needed.")),
    ]
    res = run_agent("q", USER, "req-1")
    assert res.proposal_id == 1 and world.proposals == [("B102", 2500)]


def test_over_cap_proposal_is_refused_and_the_model_can_retry(world):
    world.script = [
        turn(tool("t1", "search_policies", query="closed")),
        turn(
            tool(
                "t2",
                "propose_compensation",
                booking_id="B102",
                amount_cents=21900,
                reason="Full refund please",
                citations=["ride-closure-v2"],
            )
        ),
        turn(text("I cannot offer that [doc:ride-closure-v2].")),
    ]
    res = run_agent("Refund the full $219", USER, "req-1")
    refusal = last_user_content(world.calls[2])[0]
    assert refusal["is_error"] and "$25.00" in refusal["content"]
    assert res.proposal_id is None and world.proposals == []


def test_policy_silent_when_the_model_escalates_with_no_sources(world):
    world.script = [
        turn(tool("t1", "escalate", reason="Policy does not cover drones")),
        turn(text("Policy does not cover this. I escalated it to a supervisor.")),
    ]
    res = run_agent("Can a guest fly a drone?", USER, "req-1")
    assert res.policy_silent and res.escalated and res.citations == []


def test_step_limit_raises(world):
    world.script = [turn(tool("t1", "get_booking", booking_id="B102"))]
    world.repeat = True
    with pytest.raises(StepLimitReached):
        run_agent("q", USER, "req-1", max_steps=3)
    assert len(world.calls) == 3


def test_refusal_escalates_instead_of_answering(world):
    world.script = [turn(text(""), stop="refusal")]
    res = run_agent("q", USER, "req-1")
    assert res.escalated and res.answer


def test_cut_off_answer_is_not_returned(world):
    world.script = [turn(text("Half an ans"), stop="max_tokens")]
    res = run_agent("q", USER, "req-1")
    assert res.escalated and "Half an ans" not in res.answer


def test_one_trace_per_model_call_and_per_tool_call(world):
    world.script = [turn(tool("t1", "search_policies", query="x")), turn(text("done"))]
    run_agent("q", USER, "req-1")
    steps = [t[1] for t in world.traces]
    assert steps == ["model_call", "tool_call", "model_call"]
    assert all(t[0] == "req-1" for t in world.traces)


def test_extract_citations_still_works():
    assert agent.extract_citations("[doc:a] and [doc:b] and [doc:a]") == ["a", "b"]
