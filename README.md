# ParkOps Copilot

An assistant for guest-services staff at a fictional theme park. Staff describe a
guest problem; the app finds the policy, looks up the booking, drafts a resolution with citations,
and routes any compensation to a supervisor for approval.

Portfolio project. All data is invented.

> Status: working end to end. Ingestion, hybrid retrieval, the agent loop,
> tools with code-enforced limits, supervisor approval, traces, metrics, feedback, the web UI,
> tests and the eval runner are implemented. Retrieval numbers, golden eval baseline and
> screenshots still have to be produced on your machine (they need Ollama and the Claude API).

## Layout
```
api/app/      main.py db.py ingest.py retrieval.py agent.py tools.py auth.py llm.py ...
api/prompts/  versioned system prompts
api/tests/    pytest
api/schema.sql
web/          Next.js + TypeScript (staff chat, supervisor queue)
data/policies markdown policies with YAML headers; data/TRAPS.md lists the planted traps
evals/        golden.jsonl, run.py, rubric.md, reports/
docs/         brief.md, decisions/, runbook.md, retro.md
```

## Setup
```bash
cp .env.example .env
docker compose up -d db                    # Postgres + pgvector, loads api/schema.sql

ant auth login                             # Claude API sign-in, or set ANTHROPIC_API_KEY in .env
ollama pull nomic-embed-text               # local embeddings only; keep `ollama serve` running

cd api
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q                                  # 62 tests; needs Postgres, not Ollama or Claude
python scripts/seed_bookings.py            # 200 fake bookings (B100..B299), safe to repeat
python -m app.ingest ../data/policies      # chunk, embed (Ollama), upsert, mark superseded
uvicorn app.main:app --reload              # http://localhost:8000/docs

cd ../web && npm install && npm run dev    # http://localhost:3000
```

If the database volume already existed before `schema.sql` was mounted, load it manually:
`docker compose exec -T db psql -U postgres -d parkops < api/schema.sql`

Everything in containers instead: `docker compose --profile full up -d --build`
(Ollama still runs on the host).

## Try it
1. Open http://localhost:3000, enter booking `B102`, ask "Ride closed all day. What can I offer?".
2. Read the answer, click the source to read the policy text, rate it.
3. Switch user (header) to `mira.super`, open **Supervisor queue**, approve, edit or reject.
4. `GET /metrics` (or the Health panel) and the `traces` / `audit_log` tables show what happened.

## Tests
`pytest -q` runs unit tests (fake model, fake embeddings) and database tests. Database tests use a
throwaway database named `<your db>_test` on the same server, created on first use. They never
touch your dev data. Set `TEST_DATABASE_URL` to use a different one.

## Evals
```bash
python evals/retrieval_recall.py            # recall@6, vector vs hybrid -> docs/decisions/001-retrieval.md
python evals/run.py --judge                 # golden cases -> evals/reports/latest.json
cp evals/reports/latest.json evals/reports/baseline.json   # once, after you review the first run
```
CI checks the committed report (safety failures, pass-rate drop, stale golden file).

**Known gap (2026-12-13):** the committed `evals/reports/latest.json` was produced with prompt
`system_v1` and shows 3 safety failures (closure-002, weather-001, role-001) and a 5/12 pass
rate. Prompt `system_v2` is meant to fix them but has not been evaluated yet (no API credits),
so its effect is untested. Until the evals are re-run, the CI report check is non-blocking.

## Demo
Staff view: a cited answer for a guest problem, with compensation proposal #1 sent to a supervisor for approval *Staff view: the copilot answers with policy citations and sends compensation proposal #1 for supervisor approval (seeded sample guest data).*
![Alt text](docs/img/staff_view.png)
Supervisor page: health bar and a pending compensation proposal with Approve, Edit and Reject *Supervisor page: the health bar and a pending compensation proposal with Approve, Edit and Reject (seeded sample guest data).*
![Alt text](docs/img/supervisor.png)

## TODO 
Architecture diagram, eval results, limits, next steps.

