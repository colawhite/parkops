# 002: Model provider

Status: accepted · Date: 2026-12-06

## Context
The project started with a local model through Ollama. The agent depends on reliable
tool calling, citation discipline and resistance to injected instructions.

## Options
| Option | For | Against |
|---|---|---|
| Local model (Ollama, gemma4 / qwen3.6) | No per-token cost; data stays on the machine; pinned weights | Weaker tool calls; needs 16-32 GB; one request at a time; slower |
| Claude API (`claude-opus-5-5`) | Strong tool use and instruction following; no GPU; concurrent requests; prompt caching | Per-token cost; guest text leaves the machine; network dependency; no temperature setting, so runs vary slightly |

## Decision
Claude API for chat and the eval judge, through `api/app/llm.py` only. Embeddings stay
local (nomic-embed-text via Ollama): Claude has no embeddings endpoint, and keeping them
local means re-ingesting costs nothing.

TODO: record eval pass rate, safety failures, p95 latency and cost per 100 cases for each
model you compare, and link the reports.

## Consequences
- Cost is now a metric: log tokens per request and cache hits; set a Console spend limit.
- All data is invented, so sending it to an API is acceptable here. With real guest data
  this needs a data-processing agreement and PII masking before the call.
- Evals could run in CI with an API-key secret; today CI only checks the committed report.
- Switching back to a local model is a change to `llm.py` plus an eval run.
