import json
from pathlib import Path

from app.ingest import parse_policy

ROOT = Path(__file__).resolve().parents[2]


def test_retrieval_questions_reference_real_docs():
    ids = {
        parse_policy(p.read_text(encoding="utf-8")).doc_id
        for p in (ROOT / "data" / "policies").glob("*.md")
    }
    lines = (ROOT / "evals" / "retrieval_questions.jsonl").read_text().splitlines()
    cases = [json.loads(x) for x in lines if x.strip()]
    assert sum(bool(c["expect_docs"]) for c in cases) >= 20
    for c in cases:
        assert set(c["expect_docs"]) | set(c["forbid_docs"]) <= ids, c["id"]
