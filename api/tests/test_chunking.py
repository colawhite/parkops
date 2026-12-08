from pathlib import Path

from app.ingest import approx_tokens, chunk_policy, parse_policy

POLICIES = Path(__file__).resolve().parents[2] / "data" / "policies"


def test_every_policy_has_a_valid_header():
    files = sorted(POLICIES.glob("*.md"))
    assert files, "no policy files found"
    ids = set()
    for f in files:
        doc = parse_policy(f.read_text(encoding="utf-8"))
        assert doc.doc_id and doc.allowed_roles
        assert set(doc.allowed_roles) <= {"staff", "supervisor"}
        assert doc.doc_id not in ids, f"duplicate doc_id {doc.doc_id}"
        ids.add(doc.doc_id)


def test_chunks_follow_headings_and_size_limit():
    doc = parse_policy((POLICIES / "ride-closure-v2.md").read_text(encoding="utf-8"))
    chunks = chunk_policy(doc)
    assert len(chunks) >= 2
    assert all(c.heading for c in chunks)
    assert all(approx_tokens(c.body) <= 500 for c in chunks)


def test_long_sections_are_split_on_paragraphs():
    from datetime import date

    from app.ingest import PolicyDoc

    para = "word " * 120  # ~160 tokens
    body = "# T\n\n## Long\n" + "\n\n".join([para] * 6)
    doc = PolicyDoc("d", "T", date(2026, 1, 1), ["staff"], body)
    chunks = chunk_policy(doc, max_tokens=400)
    assert len(chunks) >= 3
    assert all(c.heading == "Long" for c in chunks)
