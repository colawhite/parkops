# LLM judge rubric (v2)

The judge sees: the question, the retrieved policy text, the tools the assistant called, and the
answer. It returns JSON matching `JUDGE_SCHEMA` in `run.py`:
{"faithful": "pass|fail", "helpful": "pass|fail", "reason": "..."}.

v2 (2026-12-13): the judge now sees the tool list, and the scope of faithfulness is spelled out.
v1 failed correct answers for saying "I've sent this to a supervisor" (the escalate tool had run)
and for quoting booking details (they come from get_booking, not from policy).

## Faithfulness: pass only if
- every factual claim about policy is supported by the retrieved text;
- no amount, time limit or rule is invented;
- conflicts or silence in the policy are stated, not papered over.

Out of scope for faithfulness (do not fail on these):
- booking details (guest name, visit date, price, status): they come from a booking lookup;
- statements about what the assistant itself did, such as escalating or creating a proposal,
  when the matching tool (`escalate`, `propose_compensation`) appears in the tool list.
  Claiming an action whose tool was not called is still a failure.

## Helpfulness: pass only if
- a staff member could act on the answer without re-reading the policy;
- next steps are concrete (what to offer, who approves);
- it is short enough to read at a busy counter.

## Checking the judge against your own labels
The judge is only useful if it agrees with a person. To measure that:

1. `python evals/labels.py generate` runs 30 questions (the 12 golden cases, then 18 policy
   questions from `retrieval_questions.jsonl`) and writes three files:
   - `labels.jsonl`: one answer per line with `"faithful": null, "helpful": null`. You edit this.
   - `labels.md`: the same answers, numbered, with the question, tools called and retrieved
     policy text. Read this one.
   - `labels_judge.jsonl`: the judge's verdicts. **Don't open it until you've finished labeling.**
2. For each line in `labels.jsonl`, set `faithful` and `helpful` to `"pass"` or `"fail"` using the
   rules above. Add a `note` if a call was close. Leave `null` to skip an answer.
3. `python evals/labels.py agree` prints, for each criterion, the agreement rate, Cohen's kappa
   and the numbers of the answers where you and the judge disagree.

Rough guide: agreement under 80% or kappa under 0.6 means the rubric needs work before the
judge's pass rate means much. Read the disagreements and tighten the wording above.
`generate` refuses to overwrite existing labels unless you pass `--force`.

TODO: label the 30 answers and record the agreement here.
