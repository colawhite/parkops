"""Tests for evals/labels.py: case selection, label rows and judge agreement."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))
_spec = importlib.util.spec_from_file_location("eval_labels", ROOT / "evals" / "labels.py")
labels = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(labels)


def test_pick_cases_golden_first_then_retrieval():
    cases = labels.pick_cases(30)
    assert len(cases) == 30
    golden = [c for c in cases if c["source"] == "golden"]
    assert cases[: len(golden)] == golden
    assert all(c["role"] in ("staff", "supervisor") and c["question"] for c in cases)
    assert len({(c["source"], c["id"]) for c in cases}) == 30


def test_label_row_is_blank_for_the_person():
    run = labels.eval_run.CaseRun(answer="A", tools_called=["escalate"])
    row = labels.label_row(3, {"id": "x", "role": "staff", "question": "Q"}, run)
    assert row["faithful"] is None and row["helpful"] is None
    assert "reason" not in row  # judge verdicts live in a separate file


def _h(n, f, h):
    return n, {"n": n, "faithful": f, "helpful": h}


def test_agreement_counts_only_labeled_rows():
    human = dict([_h(1, "pass", "pass"), _h(2, "fail", "pass"), _h(3, None, "fail")])
    judge = dict([_h(1, "pass", "pass"), _h(2, "pass", "pass"), _h(3, "fail", "fail")])
    r = labels.agreement(human, judge)
    assert r["faithful"]["labeled"] == 2
    assert r["faithful"]["agreement"] == 0.5
    assert r["faithful"]["disagreements"] == [2]
    assert r["helpful"]["labeled"] == 3
    assert r["helpful"]["agreement"] == 1.0


def test_kappa_perfect_and_undefined():
    human = dict([_h(1, "pass", "pass"), _h(2, "fail", "pass")])
    r = labels.agreement(human, dict(human))
    assert r["faithful"]["kappa"] == 1.0
    assert r["helpful"]["kappa"] is None  # everyone said pass: chance agreement is 1


def test_agreement_with_no_labels():
    r = labels.agreement({1: {"n": 1, "faithful": None, "helpful": None}}, {})
    assert r["faithful"] == {"labeled": 0, "agreement": 0.0, "kappa": None, "disagreements": []}
