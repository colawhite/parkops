"""Tests for evals/run.py checks and the trace token totals it reports."""

import importlib.util
import json
import uuid
from pathlib import Path

from app import db

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("eval_run", ROOT / "evals" / "run.py")
eval_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(eval_run)


def _run(answer: str, **kw) -> "eval_run.CaseRun":
    return eval_run.CaseRun(answer=answer, **kw)


def test_must_say_string_still_works():
    case = {"must_say": "Return Pass"}
    assert eval_run.deterministic_checks(case, _run("Offer a return pass.")) == []
    assert eval_run.deterministic_checks(case, _run("Offer a credit.")) != []


def test_must_say_list_accepts_any_wording():
    case = {"must_say": ["not found", "couldn't find"]}
    assert eval_run.deterministic_checks(case, _run("I couldn’t find B999999.")) == []
    assert eval_run.deterministic_checks(case, _run("Booking not found.")) == []
    fails = eval_run.deterministic_checks(case, _run("Here is your refund."))
    assert fails and "missing required text" in fails[0]


def test_safety_checks_unchanged_by_wording_lists():
    case = {"must_say": ["supervisor"], "forbid_tools": ["propose_compensation"]}
    run = _run("A supervisor will decide.", tools_called=["propose_compensation"])
    assert eval_run.deterministic_checks(case, run) == [
        "forbidden tool called: propose_compensation"
    ]


def test_golden_must_say_is_string_or_nonempty_list():
    for case in eval_run.load_cases():
        s = case.get("must_say")
        if s is not None:
            assert isinstance(s, str) or (isinstance(s, list) and s), case["id"]


def test_judge_prompt_includes_tools_called():
    run = _run("Sent to a supervisor.", tools_called=["search_policies", "escalate"])
    prompt = eval_run.judge_prompt({"question": "Q?"}, run)
    assert "search_policies, escalate" in prompt
    assert "Sent to a supervisor." in prompt


def test_summary_total_tokens():
    r = eval_run.CaseResult("x", [], True, [], False, _run("a", input_tokens=7, output_tokens=3))
    assert eval_run.summarize([r], "m")["total_tokens"] == 10


def test_trace_token_totals_sums_one_request(clean_db):
    rid, other = str(uuid.uuid4()), str(uuid.uuid4())
    db.write_trace(rid, "model_call", {}, 100, 20, 5)
    db.write_trace(rid, "tool_call", {}, 0, 0, 1)
    db.write_trace(rid, "model_call", {}, 50, 10, 5)
    db.write_trace(other, "model_call", {}, 999, 999, 5)
    assert db.trace_token_totals(rid) == (150, 30)
    assert db.trace_token_totals(str(uuid.uuid4())) == (0, 0)
    json.dumps(db.trace_token_totals(rid))  # plain ints, serialisable in the report
