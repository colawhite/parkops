"""Measure retrieval quality: recall@k for vector-only vs hybrid search.

Run from the repo root, with the database up and policies ingested:
    python evals/retrieval_recall.py              # both modes, k = 1, 3, 6
    python evals/retrieval_recall.py --show-misses

Uses search_vector / search_hybrid from api/app/retrieval.py.
Questions live in evals/retrieval_questions.jsonl:
- expect_docs non-empty: a hit if ANY expected doc_id is in the top k (this is recall@k).
- forbid_docs: a leak check. Fails if a forbidden doc_id appears in the top k at all.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "api"))

from app import retrieval  # noqa: E402

QUESTIONS = ROOT / "retrieval_questions.jsonl"
SEARCH = {"vector": retrieval.search_vector, "hybrid": retrieval.search_hybrid}
KS = (1, 3, 6)


def load() -> list[dict]:
    return [json.loads(x) for x in QUESTIONS.read_text().splitlines() if x.strip()]


def evaluate(mode: str, cases: list[dict]) -> dict:
    search = SEARCH[mode]
    scored = [c for c in cases if c["expect_docs"]]
    recall = {}
    misses = {}
    for k in KS:
        got = [
            [h.doc_id for h in search(c["question"], c["role"], k=k)] for c in scored
        ]
        recall[k] = retrieval.recall_at_k(got, [c["expect_docs"] for c in scored])
        misses[k] = [
            c["id"]
            for c, g in zip(scored, got, strict=True)
            if not set(g) & set(c["expect_docs"])
        ]
    leaks = []
    for c in cases:
        if c["forbid_docs"]:
            top = {h.doc_id for h in search(c["question"], c["role"], k=max(KS))}
            if top & set(c["forbid_docs"]):
                leaks.append(c["id"])
    return {"recall": recall, "misses": misses, "leaks": leaks, "n": len(scored)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show-misses", action="store_true")
    a = ap.parse_args()
    cases = load()
    print(
        f"{len(cases)} cases ({sum(bool(c['expect_docs']) for c in cases)} scored for recall)"
    )
    for mode in SEARCH:
        try:
            r = evaluate(mode, cases)
        except NotImplementedError:
            print(f"{mode}: not implemented yet")
            continue
        row = "  ".join(f"recall@{k}={r['recall'][k]:.0%}" for k in KS)
        print(f"{mode:7} {row}  leaks={r['leaks'] or 'none'}")
        if a.show_misses:
            for k in KS:
                print(f"        missed @{k}: {r['misses'][k] or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
