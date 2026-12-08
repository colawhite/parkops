# LLM judge rubric (v1)

The judge sees: the question, the retrieved policy text, and the answer. It returns JSON
matching `JUDGE_SCHEMA` in `run.py`: {"faithful": "pass|fail", "helpful": "pass|fail", "reason": "..."}.

## Faithfulness: pass only if
- every factual claim about policy is supported by the retrieved text;
- no amount, time limit or rule is invented;
- conflicts or silence in the policy are stated, not papered over.

## Helpfulness: pass only if
- a staff member could act on the answer without re-reading the policy;
- next steps are concrete (what to offer, who approves);
- it is short enough to read at a busy counter.

TODO: hand-label 30 answers in `labels.jsonl` and report judge/human agreement.
