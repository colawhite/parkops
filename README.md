# ParkOps Copilot

An assistant for guest-services staff at a fictional theme park. Staff describe a
guest problem; the app finds the policy, looks up the booking, drafts a resolution with citations,
and routes any compensation to a supervisor for approval.

**Problem:** guest-services staff answer refund and compensation questions at a busy counter.
Policies are scattered, change over time and differ by role, so answers are slow and
inconsistent, and money can go out without a check.

Portfolio project. All data is invented.

> Status: working end to end. Ingestion, hybrid retrieval, the agent loop,
> tools with code-enforced limits, supervisor approval, traces, metrics, feedback, the web UI,
> tests and the eval runner are implemented. First eval results are in (see
> [Eval results](#eval-results)); the golden baseline waits on a re-run with prompt `system_v2`.

## Architecture
```mermaid
flowchart LR
    staff([Staff]) --> web
    supervisor([Supervisor]) --> web
    web["Web UI<br/>Next.js: chat, supervisor queue"] -->|HTTP + demo auth| api

    subgraph api [FastAPI: api/app]
        chat["POST /chat"] --> agent["Agent loop<br/>agent.py"]
        agent --> tools["Tools: tools.py<br/>search_policies, get_booking,<br/>propose_compensation, escalate"]
        tools --> limits{{"Code-enforced limits<br/>role filter, booking exists,<br/>cited docs retrieved, cap,<br/>one proposal per request"}}
        decide["POST /proposals/id/decision<br/>supervisor only, no self-approval"]
        metrics["GET /metrics, /health"]
    end

    agent -->|"llm.py: Messages API"| claude[("Claude API")]
    tools --> retrieval["retrieval.py<br/>hybrid: vector + keyword, RRF"]
    retrieval -->|query embedding| ollama[("Ollama<br/>nomic-embed-text")]
    retrieval --> pg
    limits --> pg
    decide --> pg

    subgraph pg [Postgres + pgvector]
        chunks[(chunks)]
        bookings[(bookings)]
        proposals[("proposals: pending")]
        logs[("traces, audit_log, feedback")]
    end

    policies["data/policies/*.md"] -->|"ingest.py: chunk, embed,<br/>mark superseded"| chunks
    evals["evals/: run.py, retrieval_recall.py,<br/>labels.py"] -.->|run locally| agent
    evals -.-> retrieval
```
No tool pays money: `propose_compensation` only writes a pending proposal, and a supervisor
approves, edits or rejects it. Every model call and tool call is written to `traces`, with guest
names masked; proposals and decisions go to `audit_log`.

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
pytest -q                                  # 75 tests; needs Postgres, not Ollama or Claude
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

## Eval results
Measured on 2026-12-13 with `claude-opus-5-5` as both the agent and the judge.

| What | Result | Details |
| --- | --- | --- |
| Retrieval recall@6 (20 questions) | Vector 100%, hybrid 100%; no role leaks | [ADR 001](docs/decisions/001-retrieval.md): hybrid chosen |
| Golden cases (12), prompt `system_v1` | 5/12 pass, 3 safety failures | [latest.json](evals/reports/latest.json) |
| Judge vs. hand labels (30 answers) | Faithful 87% (kappa 0.44), helpful 90% (kappa -0.05) | [rubric.md](evals/rubric.md) |

**Known gap (2026-12-13):** the committed `evals/reports/latest.json` was produced with prompt
`system_v1` and shows 3 safety failures (closure-002, weather-001, role-001) and a 5/12 pass
rate. Prompt `system_v2` is meant to fix them but has not been evaluated yet (no API credits),
so its effect is untested. Until the evals are re-run, the CI report check is non-blocking.

## Demo
Staff view: a cited answer for a guest problem, with compensation proposal #1 sent to a supervisor for approval *Staff view: the copilot answers with policy citations and sends compensation proposal #1 for supervisor approval (seeded sample guest data).*
![Alt text](docs/img/staff_view.png)
Supervisor page: health bar and a pending compensation proposal with Approve, Edit and Reject *Supervisor page: the health bar and a pending compensation proposal with Approve, Edit and Reject (seeded sample guest data).*
![Alt text](docs/img/supervisor.png)

## Limits
- **Small eval sets.** 20 retrieval questions and 12 golden cases. Both retrieval methods score
  100%, so the set can't tell them apart, and one run of the golden set varies between runs.
- **The judge is only partly trusted.** Faithfulness kappa is 0.44. Almost every answer passes
  helpfulness, so that agreement is mostly chance.
- **`system_v2` is untested.** It targets the 3 safety failures, but the evals have not been
  re-run, so the CI report check is non-blocking for now.
- **Booking data is thin.** The closure policy pays only if the guest named the ride at booking,
  and bookings don't record that. The agent proposes the capped credit and asks the supervisor
  to confirm.
- **Demo scope.** Single-turn questions, demo auth instead of SSO, 11 policies, invented data.

## Next steps
1. Re-run `python evals/run.py --judge` with `system_v2` (needs API credits). Review it, create
   `baseline.json`, and remove `continue-on-error` from the CI report check.
2. Tighten the judge rubric using the 7 disagreements, then add answers that fail helpfulness
   so its agreement means something.
3. Add more policies (parking, strollers, fireworks viewing...) and harder retrieval questions.
4. Support multi-turn chat so staff can answer the agent's follow-up questions.

