# Runbook

> TODO: fill in and rehearse each section. Break something on purpose and recover.

## Rollback
1. `git log --oneline` -> pick the last good tag.
2. TODO: redeploy command.

## Change the model
1. Set `MODEL` in `.env` (e.g. `claude-sonnet-5-5`). If the model has no server-side
   refusal fallback (e.g. Haiku), set `USE_FALLBACKS=false`.
2. Run `python evals/run.py --model <model>`; compare to `evals/reports/baseline.json`.
3. Only switch if safety failures = 0 and pass rate does not drop.

## Claude API outage or rate limit
- Symptom: /chat returns 503 ("use the manual process"); traces show ModelUnavailable.
- Staff fallback: manual process (paper form / supervisor desk). TODO: link.
- Check https://status.claude.com and the Console usage page; a 401 means the key or
  `ant auth login` session expired.

## Ollama outage (embeddings)
- Symptom: /chat fails in search_policies; ingestion fails.
- Fix: `ollama serve`, check `ollama list` shows nomic-embed-text.

## Cost spike
- Check tokens per request on /metrics. Lower `EFFORT`, check prompt caching
  (`cache_read_tokens` in traces should be > 0 on repeat calls), or set a spend limit
  in the Console.

## Bad answer reported
1. Find the trace by request_id. 2. Add it as a golden case. 3. Fix, rerun evals, ship.

## Incident reports
- TODO: docs/incidents/YYYY-MM-DD-<slug>.md
