# 001: Retrieval approach

Status: draft · Date: 2026-12-13

## Context
Policies are short markdown docs with role restrictions and superseded versions.

## Options measured
| Approach | recall@6 (20 questions) | Notes |
|---|---|---|
| Vector only (nomic-embed-text) | 100% (20/20) | recall@1 100%, recall@3 100%. No role leaks (2 leak-check cases). |
| Hybrid (vector + keyword, RRF k=60) | 100% (20/20) | recall@1 95% (missed r18, "most I can approve per booking"), recall@3 100%. No role leaks. |

## Decision
Measured 2026-12-13 with `python evals/retrieval_recall.py` (22 cases, 20 scored, 24 chunks from 11 docs). Both approaches tie at recall@6, so this set does not separate them.

TODO: pick based on the numbers above.

## Consequences
TODO
