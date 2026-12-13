# 001: Retrieval approach

Status: accepted · Date: 2026-12-13

## Context
Policies are short markdown docs with role restrictions and superseded versions.

## Options measured
| Approach | recall@6 (20 questions) | Notes |
| --- | --- | --- |
| Vector only (nomic-embed-text) | 100% (20/20) | recall@1 100%, recall@3 100%. No role leaks (2 leak-check cases). |
| Hybrid (vector + keyword, RRF k=60) | 100% (20/20) | recall@1 95% (missed r18, "most I can approve per booking"), recall@3 100%. No role leaks. |

## Decision
Measured 2026-12-13 with `python evals/retrieval_recall.py` (22 cases, 20 scored, 24 chunks from 11 docs). Both approaches tie at recall@6, so this set does not separate them.

Use hybrid retrieval (vector plus keyword), with vector-only as the fallback. At recall@6 both approaches score 100% (20/20) with no role leaks, so this question set can't separate them. Hybrid is the default because policy questions often depend on exact terms such as "refund", "rain check" and booking limits, which keyword matching handles well. Revisit if a larger question set shows a difference.

## Consequences
- Hybrid costs a little more complexity: two searches to merge and tune.
- At recall@1 hybrid scored 95% and vector 100%. Hybrid missed r18 ("most I can approve per booking"), so ranking may need tuning, for example the merge weights.
- The question set is small (20 scored) and can't show the methods differ. Add harder, more varied questions before trusting either.
- If hybrid doesn't beat vector on a bigger set, switch to vector-only for simplicity.
