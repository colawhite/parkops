"""Hand labels for the LLM judge: measure how often the judge agrees with a person.

Run from the repo root, with the database up, policies ingested and the Claude API reachable:
    python evals/labels.py generate          # 30 answers -> labels.jsonl (you fill in) and
                                             #   labels_judge.jsonl (judge verdicts, kept apart)
    python evals/labels.py agree             # compare your labels to the judge

Label blind: fill in labels.jsonl before you open labels_judge.jsonl.
labels.jsonl has one answer per line. Set "faithful" and "helpful" to "pass" or "fail"
(rubric.md says what each means) and optionally add a "note". Leave a line as null to skip it.
labels.md shows the same answers in a readable form.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LABELS = ROOT / "labels.jsonl"
JUDGE = ROOT / "labels_judge.jsonl"
READABLE = ROOT / "labels.md"
QUESTIONS = ROOT / "retrieval_questions.jsonl"
CRITERIA = ("faithful", "helpful")

sys.path.insert(0, str(ROOT))
import run as eval_run  # noqa: E402


def pick_cases(n: int) -> list[dict]:
    """All golden cases first, then retrieval questions (policy-only) until there are n."""
    golden = [{"source": "golden", **c} for c in eval_run.load_cases()]
    extra = [
        {"source": "retrieval", "id": q["id"], "role": q["role"], "question": q["question"]}
        for q in (json.loads(x) for x in QUESTIONS.read_text().splitlines() if x.strip())
    ]
    return (golden + extra)[:n]


def label_row(n: int, case: dict, run: "eval_run.CaseRun") -> dict:
    return {
        "n": n,
        "case_id": case["id"],
        "role": case["role"],
        "question": case["question"],
        "tools_called": run.tools_called,
        "answer": run.answer or f"(error: {run.error})",
        "faithful": None,
        "helpful": None,
        "note": "",
    }


def readable(rows: list[dict], runs: list) -> str:
    out = ["# Answers to label\n", "Edit `labels.jsonl`, not this file. Same numbering.\n"]
    for row, run in zip(rows, runs, strict=True):
        policy = "\n\n".join(run.policy_text) or "(none)"
        out += [
            f"\n---\n\n## {row['n']}. {row['case_id']} ({row['role']})\n",
            f"**Question:** {row['question']}\n",
            f"**Tools called:** {', '.join(row['tools_called']) or '(none)'}\n",
            f"<details><summary>Retrieved policy text</summary>\n\n{policy}\n\n</details>\n",
            f"**Answer:**\n\n{row['answer']}\n",
        ]
    return "\n".join(out)


def generate(n: int, model: str, judge_model: str, force: bool) -> int:
    if LABELS.exists() and not force:
        print(f"{LABELS.name} exists; pass --force to overwrite (your labels would be lost)")
        return 1
    cases = pick_cases(n)
    rows, judged, runs = [], [], []
    for i, case in enumerate(cases, 1):
        print(f"[{i}/{len(cases)}] {case['id']}", flush=True)
        run = eval_run.run_case(case, model)
        verdict = (
            {"faithful": None, "helpful": None, "reason": "run error"}
            if run.error
            else eval_run.judge(case, run, judge_model)
        )
        rows.append(label_row(i, case, run))
        judged.append({"n": i, "case_id": case["id"], **verdict})
        runs.append(run)
    LABELS.write_text("".join(json.dumps(r) + "\n" for r in rows))
    JUDGE.write_text("".join(json.dumps(r) + "\n" for r in judged))
    READABLE.write_text(readable(rows, runs))
    print(f"wrote {LABELS.name}, {READABLE.name} and {JUDGE.name} (don't open it until done)")
    return 0


def load(path: Path) -> dict[int, dict]:
    return {r["n"]: r for r in (json.loads(x) for x in path.read_text().splitlines() if x.strip())}


def agreement(human: dict[int, dict], judge: dict[int, dict]) -> dict:
    """Per criterion: items both labeled, raw agreement, Cohen's kappa, disagreements."""
    result = {}
    for c in CRITERIA:
        pairs = [
            (n, h[c], judge[n][c])
            for n, h in sorted(human.items())
            if h.get(c) in ("pass", "fail") and judge.get(n, {}).get(c) in ("pass", "fail")
        ]
        total = len(pairs)
        agree = sum(a == b for _, a, b in pairs)
        po = agree / total if total else 0.0
        ph = sum(a == "pass" for _, a, _ in pairs) / total if total else 0.0
        pj = sum(b == "pass" for _, _, b in pairs) / total if total else 0.0
        pe = ph * pj + (1 - ph) * (1 - pj)
        kappa = (po - pe) / (1 - pe) if total and pe < 1 else None
        result[c] = {
            "labeled": total,
            "agreement": po,
            "kappa": kappa,
            "disagreements": [n for n, a, b in pairs if a != b],
        }
    return result


def agree() -> int:
    for p in (LABELS, JUDGE):
        if not p.exists():
            print(f"missing {p.name}; run `python evals/labels.py generate` first")
            return 1
    human, judge = load(LABELS), load(JUDGE)
    for c, r in agreement(human, judge).items():
        if not r["labeled"]:
            print(f"{c:9} no labels yet")
            continue
        k = "n/a" if r["kappa"] is None else f"{r['kappa']:.2f}"
        print(
            f"{c:9} {r['agreement']:.0%} agreement on {r['labeled']} labels"
            f"  kappa={k}  disagree on #{r['disagreements'] or '-'}"
        )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--n", type=int, default=30)
    g.add_argument("--model", default="claude-opus-5-5")
    g.add_argument("--judge-model", default=None)
    g.add_argument("--force", action="store_true")
    sub.add_parser("agree")
    a = ap.parse_args()
    if a.cmd == "generate":
        return generate(a.n, a.model, a.judge_model or a.model, a.force)
    return agree()


if __name__ == "__main__":
    sys.exit(main())
