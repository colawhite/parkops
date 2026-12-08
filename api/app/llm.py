"""The ONLY module that talks to a model provider. Swap models here and nowhere else.

- Chat (agent + judge): Claude through the Anthropic SDK (`anthropic`).
- Embeddings: nomic-embed-text through a local Ollama. Claude has no embeddings
  endpoint, and a local embedder keeps ingestion free and offline.

Every chat call returns token counts and latency so traces and the metrics page
can report them.
"""

import time
from dataclasses import dataclass
from typing import Any

import anthropic
import httpx
from ollama import Client as OllamaClient

from .config import get_settings

DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "

# Server-side refusal fallback: if Claude's safety classifiers decline a request, the API
# re-runs it on Anthropic's recommended fallback model inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

_claude: anthropic.Anthropic | None = None
_ollama: OllamaClient | None = None


class ModelUnavailable(RuntimeError):
    """Raised when the model provider cannot be reached after the SDK's own retries."""


def claude() -> anthropic.Anthropic:
    """Lazily create one client, so importing this module needs no credentials."""
    global _claude
    if _claude is None:
        s = get_settings()
        _claude = anthropic.Anthropic(
            # None -> the SDK looks for ANTHROPIC_API_KEY in the environment,
            # then an `ant auth login` profile.
            api_key=s.anthropic_api_key or None,
            timeout=s.llm_timeout_s,
            max_retries=2,  # the SDK retries 429/5xx/connection errors with backoff
        )
    return _claude


def ollama() -> OllamaClient:
    global _ollama
    if _ollama is None:
        _ollama = OllamaClient(host=get_settings().ollama_url, timeout=60)
    return _ollama


def ollama_ok() -> bool:
    """True if the local Ollama answers within one second (used by /health)."""
    try:
        httpx.get(f"{get_settings().ollama_url}/api/tags", timeout=1.0).raise_for_status()
        return True
    except Exception:
        return False


@dataclass
class ChatResult:
    content: list[Any]  # content blocks: "thinking", "text", "tool_use" (+ "fallback")
    stop_reason: str | None  # "end_turn", "tool_use", "max_tokens", "refusal", ...
    model: str  # the model that actually answered (differs if a fallback ran)
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    latency_ms: int

    @property
    def text(self) -> str:
        """All text blocks joined. Thinking and tool_use blocks are skipped."""
        return "".join(b.text for b in self.content if b.type == "text")

    @property
    def tool_uses(self) -> list[Any]:
        return [b for b in self.content if b.type == "tool_use"]


def chat(
    messages: list,
    system: str | None = None,
    tools: list | None = None,
    model: str | None = None,
    effort: str | None = None,
    max_tokens: int | None = None,
    output_format: dict | None = None,
) -> ChatResult:
    """One Messages API call with fixed defaults from settings.

    - `system` is a separate argument, not a message in the list.
    - Thinking is always on for Claude Opus 5.5; `effort` (low..max) sets how hard it thinks.
      There is no temperature knob on current models.
    - `output_format` (a json_schema dict) forces the reply into JSON; used by the eval judge.
    - Top-level cache_control caches the stable prefix (tools + system prompt) between calls.
    """
    s = get_settings()
    output_config: dict[str, Any] = {"effort": effort or s.effort}
    if output_format:
        output_config["format"] = output_format
    kwargs: dict[str, Any] = {
        "model": model or s.model,
        "max_tokens": max_tokens or s.max_tokens,
        "messages": messages,
        "output_config": output_config,
        "cache_control": {"type": "ephemeral"},
    }
    if system:
        kwargs["system"] = system
    if tools:
        kwargs["tools"] = tools
    if s.use_fallbacks:
        kwargs["betas"] = [FALLBACK_BETA]
        kwargs["fallbacks"] = "default"

    t0 = time.perf_counter()
    try:
        resp = claude().beta.messages.create(**kwargs)
    except (anthropic.APIConnectionError, anthropic.RateLimitError) as e:
        raise ModelUnavailable(f"model provider unreachable: {e}") from e
    except anthropic.APIStatusError as e:
        if e.status_code >= 500:
            raise ModelUnavailable(f"model provider error {e.status_code}") from e
        raise  # 4xx = a bug in our request; retrying won't help, so surface it
    u = resp.usage
    return ChatResult(
        content=list(resp.content),
        stop_reason=resp.stop_reason,
        model=resp.model,
        input_tokens=(u.input_tokens or 0) + (u.cache_read_input_tokens or 0),
        output_tokens=u.output_tokens or 0,
        cache_read_tokens=u.cache_read_input_tokens or 0,
        latency_ms=int((time.perf_counter() - t0) * 1000),
    )


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed policy chunks. nomic-embed-text needs the 'search_document: ' prefix."""
    s = get_settings()
    return ollama().embed(model=s.embed_model, input=[DOC_PREFIX + t for t in texts]).embeddings


def embed_query(text: str) -> list[float]:
    """Embed a user question. nomic-embed-text needs the 'search_query: ' prefix."""
    s = get_settings()
    return ollama().embed(model=s.embed_model, input=[QUERY_PREFIX + text]).embeddings[0]
