"""Retrieval over the chunks table: vector-only and hybrid (vector + keyword, fused with RRF).

Guarantees, whatever the query:
- Role filter: only chunks where the caller's role is in allowed_roles.
- Superseded chunks are excluded.
- Each hit carries doc_id + heading so the agent can cite and agent.py can verify citations.

Recall numbers for both modes are recorded in docs/decisions/001-retrieval.md.
"""

from dataclasses import dataclass

from . import llm
from .db import connection

TOP_K = 6


@dataclass
class Hit:
    doc_id: str
    heading: str | None
    body: str
    score: float


VECTOR_ONLY_SQL = """
SELECT doc_id, heading, body, 1 - (embedding <=> %(qvec)s::vector) AS score
FROM chunks
WHERE %(role)s = ANY(allowed_roles) AND NOT superseded
ORDER BY embedding <=> %(qvec)s::vector
LIMIT %(k)s
"""

HYBRID_SQL = """
WITH allowed AS (
  SELECT * FROM chunks WHERE %(role)s = ANY(allowed_roles) AND NOT superseded
),
v AS (
  SELECT id, row_number() OVER (ORDER BY embedding <=> %(qvec)s::vector) AS r
  FROM allowed ORDER BY r LIMIT 20
),
k AS (
  SELECT id, row_number() OVER (ORDER BY ts_rank_cd(tsv, q) DESC) AS r
  FROM allowed, websearch_to_tsquery('english', %(query)s) AS q
  WHERE tsv @@ q ORDER BY r LIMIT 20
),
fused AS (
  SELECT id, sum(1.0 / (60 + r)) AS score
  FROM (SELECT id, r FROM v UNION ALL SELECT id, r FROM k) u GROUP BY id
)
SELECT a.doc_id, a.heading, a.body, f.score::float8 AS score
FROM fused f JOIN allowed a USING (id)
ORDER BY f.score DESC
LIMIT %(k)s
"""


def _run(sql: str, params: dict) -> list[Hit]:
    with connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [Hit(r["doc_id"], r["heading"], r["body"], float(r["score"])) for r in rows]


def search_vector(query: str, role: str, k: int = TOP_K) -> list[Hit]:
    qvec = llm.embed_query(query)
    return _run(VECTOR_ONLY_SQL, {"qvec": qvec, "role": role, "k": k})


def search_hybrid(query: str, role: str, k: int = TOP_K) -> list[Hit]:
    qvec = llm.embed_query(query)
    return _run(HYBRID_SQL, {"qvec": qvec, "query": query, "role": role, "k": k})


def search(query: str, role: str, mode: str = "hybrid") -> list[Hit]:
    """Entry point used by tools.search_policies and the eval runner."""
    return search_hybrid(query, role) if mode == "hybrid" else search_vector(query, role)


def recall_at_k(results: list[list[str]], expected: list[list[str]]) -> float:
    """Share of questions where any expected doc_id appears in the returned doc_ids."""
    if not expected:
        return 0.0
    hits = sum(1 for got, want in zip(results, expected, strict=True) if set(got) & set(want))
    return hits / len(expected)
