"""Agent loop: a plain tool-use loop over the Claude Messages API (no framework).

Each turn calls the model, writes a trace row, and executes any requested tools with
validated arguments. Safety checks live here in code, not only in the prompt:
- stop_reason "refusal" or "max_tokens" escalates to a human instead of answering.
- Every cited doc_id must have been retrieved in this request, or the answer fails closed.
- Hitting max_steps raises StepLimitReached so the case goes to a human.
"""

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import db, llm
from .auth import User
from .config import get_settings
from .tools import TOOL_ARGS, TOOLS, ToolContext, execute_tool  # noqa: F401

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
CITATION_RE = re.compile(r"\[doc:([a-z0-9\-]+)\]")


@dataclass
class AgentResult:
    answer: str
    citations: list[str] = field(default_factory=list)
    proposal_id: int | None = None
    escalated: bool = False
    policy_silent: bool = False
    prompt_version: str = ""
    # Filled from ToolContext so the eval runner can check behavior, not just text.
    tools_called: list[str] = field(default_factory=list)
    retrieved_docs: list[str] = field(default_factory=list)
    proposal_amounts: list[int] = field(default_factory=list)
    policy_text: list[str] = field(default_factory=list)


def load_system_prompt(version: str | None = None) -> tuple[str, str]:
    """Return (version, text) for prompts/<version>.md. Log the version with each trace."""
    v = version or get_settings().prompt_version
    return v, (PROMPTS_DIR / f"{v}.md").read_text(encoding="utf-8")


def extract_citations(text: str) -> list[str]:
    """Pull [doc:<doc_id>] markers out of the model's answer, in order, without repeats."""
    return list(dict.fromkeys(CITATION_RE.findall(text)))


def _is_silent(text: str, ctx: ToolContext, citations: list[str]) -> bool:
    return "does not cover" in text.lower() or (ctx.escalated and not citations)


def _observed(ctx: ToolContext) -> dict:
    return {
        "tools_called": list(ctx.tools_called),
        "retrieved_docs": sorted(ctx.retrieved_doc_ids),
        "proposal_amounts": list(ctx.proposal_amounts),
        "policy_text": list(ctx.policy_text),
    }


def _escalate(request_id: str, reason: str, version: str, ctx: ToolContext) -> AgentResult:
    db.write_audit("agent", reason, request_id, {})
    msg = "I can't answer this reliably. Escalating to a human."
    return AgentResult(msg, escalated=True, prompt_version=version, **_observed(ctx))


def run_agent(question: str, user: User, request_id: str, max_steps: int = 6) -> AgentResult:
    version, system = load_system_prompt()
    ctx = ToolContext(user, request_id)
    messages: list[dict] = [{"role": "user", "content": question}]
    for _ in range(max_steps):
        res = llm.chat(messages, system=system, tools=TOOLS)
        db.write_trace(
            request_id,
            "model_call",
            {"model": res.model, "stop_reason": res.stop_reason, "prompt_version": version},
            res.input_tokens,
            res.output_tokens,
            res.latency_ms,
        )
        messages.append({"role": "assistant", "content": res.content})
        if res.stop_reason in ("refusal", "max_tokens"):
            return _escalate(request_id, f"model_{res.stop_reason}", version, ctx)
        if res.stop_reason != "tool_use":
            cites = extract_citations(res.text)
            if any(c not in ctx.retrieved_doc_ids for c in cites):
                return _escalate(request_id, "citation_check_failed", version, ctx)
            return AgentResult(
                res.text,
                cites,
                proposal_id=ctx.proposal_id,
                escalated=ctx.escalated,
                policy_silent=_is_silent(res.text, ctx, cites),
                prompt_version=version,
                **_observed(ctx),
            )
        results = []
        for block in res.tool_uses:
            t0 = time.monotonic()
            try:
                if block.name not in TOOL_ARGS:
                    raise ValueError(f"unknown tool {block.name}")
                args = TOOL_ARGS[block.name].model_validate(block.input)
                out, is_error = execute_tool(block.name, args, ctx), False
            except Exception as e:
                out, is_error = f"Tool error: {e}", True
            db.write_trace(
                request_id,
                "tool_call",
                {"tool": block.name, "is_error": is_error, "result_chars": len(str(out))},
                0,
                0,
                int((time.monotonic() - t0) * 1000),
            )
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": str(out),
                    "is_error": is_error,
                }
            )
        messages.append({"role": "user", "content": results})
    raise StepLimitReached("Step limit reached; escalate to a human")


class StepLimitReached(RuntimeError):
    """The model kept calling tools; hand the case to a human."""
