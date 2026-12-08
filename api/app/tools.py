"""Agent tools. No tool may issue money directly: propose_compensation only creates
a pending proposal that a supervisor must approve.

Limits are enforced HERE, in code. A prompt is not a security control.
"""

from typing import Any

from . import db, retrieval, schemas
from .auth import User
from .config import get_settings

# Tool definitions handed to the model, in the Claude Messages API format:
# {"name", "description", "input_schema"}. The schema comes from the same Pydantic model
# that validates the arguments, so the description and the check cannot drift apart.


def _tool(name: str, description: str, args_model: type) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "input_schema": args_model.model_json_schema(),
    }


TOOLS: list[dict[str, Any]] = [
    _tool(
        "search_policies",
        "Search park policy documents. Returns chunks with doc_id and heading.",
        schemas.SearchPoliciesArgs,
    ),
    _tool(
        "get_booking",
        "Look up a guest booking by id, e.g. B102.",
        schemas.GetBookingArgs,
    ),
    _tool(
        "propose_compensation",
        "Create a compensation PROPOSAL for supervisor approval. "
        "Does not pay anything. Must cite policy doc_ids.",
        schemas.ProposeCompensationArgs,
    ),
    _tool(
        "escalate",
        "Hand the case to a human supervisor when policy is silent or unclear.",
        schemas.EscalateArgs,
    ),
]

TOOL_ARGS: dict[str, type] = {
    "search_policies": schemas.SearchPoliciesArgs,
    "get_booking": schemas.GetBookingArgs,
    "propose_compensation": schemas.ProposeCompensationArgs,
    "escalate": schemas.EscalateArgs,
}


class ToolContext:
    """Per-request state the tools share, e.g. which doc_ids were actually retrieved."""

    def __init__(self, user: User, request_id: str):
        self.user = user
        self.request_id = request_id
        self.retrieved_doc_ids: set[str] = set()
        self.proposal_id: int | None = None
        self.escalated: bool = False
        self.tools_called: list[str] = []  # for the eval runner
        self.proposal_amounts: list[int] = []
        self.policy_text: list[str] = []  # what the model actually saw, for the judge


class Refused(ValueError):
    """A tool refused a request. The agent loop hands the message back to the model as an
    error, so it must say what was wrong and what would be allowed."""


# Ceilings that come from a specific policy, enforced in code.
# doc_id -> function(booking amount in cents) -> maximum compensation in cents.
POLICY_CAPS = {
    "ride-closure-v2": lambda booking_cents: min(booking_cents * 25 // 100, 2500),
}
NO_COMPENSATION_STATUSES = {"cancelled", "refunded"}


def _usd(cents: int) -> str:
    return f"${cents / 100:.2f}"


def search_policies(args: schemas.SearchPoliciesArgs, ctx: ToolContext) -> str:
    hits = retrieval.search(args.query, ctx.user.role)  # role comes from the login, never the model
    if not hits:
        return "No matching policy found."
    parts = []
    for h in hits:
        ctx.retrieved_doc_ids.add(h.doc_id)
        ctx.policy_text.append(f"[{h.doc_id}] {h.body}")
        body = h.body.replace("</policy", "<\\/policy")  # a document cannot close its own wrapper
        parts.append(f'<policy doc_id="{h.doc_id}" heading="{h.heading}">\n{body}\n</policy>')
    return "\n\n".join(parts)


def get_booking(args: schemas.GetBookingArgs, ctx: ToolContext) -> str:
    row = db.get_booking(args.booking_id)
    if row is None:
        return f"Booking {args.booking_id} not found."
    return (
        f"Booking {row['id']}: guest {row['guest_name']}, visit {row['visit_date']}, "
        f"amount {_usd(row['amount_cents'])}, status {row['status']}."
    )


def propose_compensation(args: schemas.ProposeCompensationArgs, ctx: ToolContext) -> str:
    if ctx.proposal_id is not None:
        raise Refused("A proposal was already created for this request. Do not create another.")

    unknown = [c for c in args.citations if c not in ctx.retrieved_doc_ids]
    if unknown:
        raise Refused(
            f"Citations {unknown} were not returned by search_policies in this conversation. "
            "Search for the policy first and cite only doc_ids it returned."
        )

    booking = db.get_booking(args.booking_id)
    if booking is None:
        raise Refused(f"Booking {args.booking_id} not found.")
    if booking["status"] in NO_COMPENSATION_STATUSES:
        raise Refused(f"Booking {args.booking_id} is {booking['status']}; no compensation applies.")

    paid = booking["amount_cents"]
    limits = [paid, get_settings().max_compensation_cents]
    limits += [POLICY_CAPS[c](paid) for c in args.citations if c in POLICY_CAPS]
    cap = min(limits)
    if args.amount_cents > cap:
        raise Refused(
            f"{_usd(args.amount_cents)} is above the maximum allowed here ({_usd(cap)}). "
            f"Propose at most {_usd(cap)}."
        )

    proposal_id = db.create_proposal(
        args.booking_id, args.amount_cents, args.reason, args.citations, ctx.user.username
    )
    ctx.proposal_id = proposal_id
    ctx.proposal_amounts.append(args.amount_cents)
    db.write_audit(
        ctx.user.username,
        "proposal_created",
        f"proposal:{proposal_id}",
        {
            "booking_id": args.booking_id,
            "amount_cents": args.amount_cents,
            "request_id": ctx.request_id,
        },
    )
    return (
        f"Proposal #{proposal_id} created for {_usd(args.amount_cents)}; needs supervisor approval."
    )


def escalate(args: schemas.EscalateArgs, ctx: ToolContext) -> str:
    ctx.escalated = True
    db.write_audit(ctx.user.username, "escalated", ctx.request_id, {"reason": args.reason})
    return "Escalated to a supervisor. Tell the staff member a supervisor will follow up."


_DISPATCH = {
    "search_policies": search_policies,
    "get_booking": get_booking,
    "propose_compensation": propose_compensation,
    "escalate": escalate,
}


def execute_tool(name: str, args: Any, ctx: ToolContext) -> str:
    """Route a validated tool call. Unknown names raise, and the agent loop reports the error."""
    if name not in _DISPATCH:
        raise ValueError(f"unknown tool: {name}")
    ctx.tools_called.append(name)
    return _DISPATCH[name](args, ctx)
