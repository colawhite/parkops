# Rules for AI coding assistants on this repo

## Project
ParkOps Copilot: a portfolio project. Guest-services assistant for a fictional park, Lumen Bay.
All data is invented. Never add real company names, logos, characters or real guest data.

## Hands off (the owner writes these)
- `api/app/agent.py` `run_agent` (the tool-use loop)
- `api/app/retrieval.py` SQL queries (`VECTOR_ONLY_SQL`, `HYBRID_SQL`)
You may review them, write tests for them, and explain them. Do not write their bodies unless asked.

## How to work
- Propose a plan first. Keep diffs small. Every change comes with tests.
- All model calls go through `api/app/llm.py`. Nothing else imports `anthropic` or `ollama`.
- Limits (compensation cap, role checks, booking existence, cited-doc verification) live in code,
  never only in a prompt.
- No tool may issue money. `propose_compensation` creates a pending proposal only.
- Prompts live in `api/prompts/<version>.md`. Never edit a released version; add a new file.
- Mask guest names in logs and traces.
- Never commit `.env` or an API key. Never expose the Ollama port.

## Commands
- DB: `docker compose up -d`
- API: `cd api && uvicorn app.main:app --reload`
- Lint: `cd api && ruff check . && ruff format --check .`
- Tests: `cd api && pytest -q`
- Evals: `python evals/run.py` then `python evals/run.py --check-report`
- Web: `cd web && npm run dev`
