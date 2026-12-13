"""Database access: connection pool and small query helpers.

Keep raw SQL here (or in retrieval.py) so the rest of the app never builds SQL strings.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import get_settings

_pool: ConnectionPool | None = None


def _configure(conn: psycopg.Connection) -> None:
    register_vector(conn)


def get_pool() -> ConnectionPool:
    """Lazily create a pool so importing the app does not need a database."""
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            get_settings().database_url,
            min_size=1,
            max_size=10,
            configure=_configure,
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool


def close_pool() -> None:
    """Close the pool (call at the end of scripts and on app shutdown)."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def connection() -> Iterator[psycopg.Connection]:
    with get_pool().connection() as conn:
        yield conn


def ping() -> bool:
    """Return True if the database answers `SELECT 1`."""
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


# ---------- bookings ----------
def get_booking(booking_id: str) -> dict | None:
    """Return the booking row as a dict, or None if there is no such booking."""
    with connection() as conn:
        return conn.execute("SELECT * FROM bookings WHERE id = %s", (booking_id,)).fetchone()


# ---------- proposals ----------
def create_proposal(
    booking_id: str, amount_cents: int, reason: str, citations: list[str], created_by: str
) -> int:
    """Insert a pending proposal (status defaults to 'pending'); return the new id."""
    with connection() as conn:
        row = conn.execute(
            "INSERT INTO proposals (booking_id, amount_cents, reason, citations, created_by)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (booking_id, amount_cents, reason, citations, created_by),
        ).fetchone()
    return row["id"]


class ProposalError(Exception):
    """Base class: the decision was refused for a business reason."""


class ProposalNotFound(ProposalError):
    pass


class SelfApproval(ProposalError):
    pass


class AlreadyDecided(ProposalError):
    pass


def list_proposals(status: str | None = "pending") -> list[dict]:
    """Newest first. status=None returns every status."""
    with connection() as conn:
        return conn.execute(
            "SELECT id, booking_id, amount_cents, reason, citations, status,"
            "       created_by, decided_by, created_at"
            "  FROM proposals"
            " WHERE (%(status)s::text IS NULL OR status = %(status)s)"
            " ORDER BY created_at DESC, id DESC",
            {"status": status},
        ).fetchall()


def decide_proposal(
    proposal_id: int, decision: str, decided_by: str, amount_cents: int | None = None
) -> dict:
    """Decide a proposal exactly once. approve/edit -> 'approved', reject -> 'rejected'."""
    new_status = "rejected" if decision == "reject" else "approved"
    with connection() as conn:  # one transaction: the UPDATE and the audit row commit together
        row = conn.execute(
            "SELECT created_by, status FROM proposals WHERE id = %s", (proposal_id,)
        ).fetchone()
        if row is None:
            raise ProposalNotFound(f"proposal {proposal_id} not found")
        if row["created_by"] == decided_by:
            raise SelfApproval("you cannot decide a proposal you created")
        # The conditional UPDATE is the real lock: only one caller can flip 'pending'.
        updated = conn.execute(
            "UPDATE proposals"
            "   SET status = %(status)s,"
            "       decided_by = %(by)s,"
            "       amount_cents = COALESCE(%(amount)s, amount_cents)"
            " WHERE id = %(id)s AND status = 'pending'"
            " RETURNING id, booking_id, amount_cents, reason, citations, status,"
            "           created_by, decided_by, created_at",
            {
                "status": new_status,
                "by": decided_by,
                "amount": amount_cents if decision == "edit" else None,
                "id": proposal_id,
            },
        ).fetchone()
        if updated is None:
            raise AlreadyDecided(f"proposal {proposal_id} is already {row['status']}")
        conn.execute(
            "INSERT INTO audit_log (actor, action, target, detail) VALUES (%s, %s, %s, %s)",
            (
                decided_by,
                f"proposal_{decision}",
                str(proposal_id),
                Jsonb({"amount_cents": updated["amount_cents"], "status": new_status}),
            ),
        )
    return updated


# ---------- traces / audit ----------
def write_trace(
    request_id: str,
    step: str,
    payload: dict,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    latency_ms: int | None = None,
) -> None:
    """Append one row to traces. Payloads hold tool names and sizes, never guest names."""
    with connection() as conn:
        conn.execute(
            "INSERT INTO traces"
            " (request_id, step, payload, input_tokens, output_tokens, latency_ms)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (request_id, step, Jsonb(payload), input_tokens, output_tokens, latency_ms),
        )


def trace_token_totals(request_id: str) -> tuple[int, int]:
    """(input_tokens, output_tokens) summed over every trace row of one request."""
    with connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(input_tokens), 0) AS i, COALESCE(SUM(output_tokens), 0) AS o"
            " FROM traces WHERE request_id = %s",
            (request_id,),
        ).fetchone()
    return int(row["i"]), int(row["o"])


def write_audit(actor: str, action: str, target: str | None, detail: dict | None = None) -> None:
    """Append one row to audit_log. Never update or delete rows here."""
    with connection() as conn:
        conn.execute(
            "INSERT INTO audit_log (actor, action, target, detail) VALUES (%s, %s, %s, %s)",
            (actor, action, target, Jsonb(detail) if detail is not None else None),
        )


# ---------- feedback / metrics ----------
def save_feedback(request_id: str, rating: int, comment: str | None, created_by: str) -> None:
    with connection() as conn:
        conn.execute(
            "INSERT INTO feedback (request_id, rating, comment, created_by)"
            " VALUES (%s, %s, %s, %s)",
            (request_id, rating, comment, created_by),
        )


def metrics() -> dict:
    """Numbers for /metrics, all computed from traces, proposals, audit_log and feedback."""
    with connection() as conn:
        t = conn.execute(
            "SELECT count(DISTINCT request_id) AS requests,"
            "       coalesce(sum(input_tokens), 0)::bigint AS input_tokens,"
            "       coalesce(sum(output_tokens), 0)::bigint AS output_tokens,"
            "       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)"
            "         FILTER (WHERE step = 'model_call') AS p95_model_latency_ms,"
            "       count(*) FILTER (WHERE step = 'tool_call') AS tool_calls,"
            "       count(*) FILTER (WHERE step = 'tool_call'"
            "                        AND (payload->>'is_error')::boolean) AS tool_errors"
            "  FROM traces"
        ).fetchone()
        p = conn.execute(
            "SELECT count(*) FILTER (WHERE status = 'pending') AS pending,"
            "       count(*) FILTER (WHERE status = 'approved') AS approved,"
            "       count(*) FILTER (WHERE status = 'rejected') AS rejected"
            "  FROM proposals"
        ).fetchone()
        esc = conn.execute(
            "SELECT count(*) AS n FROM audit_log"
            " WHERE actor = 'agent' AND action IN"
            " ('model_refusal', 'model_max_tokens', 'citation_check_failed')"
        ).fetchone()
        fb = conn.execute(
            "SELECT count(*) FILTER (WHERE rating = 1) AS up,"
            "       count(*) FILTER (WHERE rating = -1) AS down FROM feedback"
        ).fetchone()
    decided = p["approved"] + p["rejected"]
    return {
        "requests": t["requests"],
        "input_tokens": t["input_tokens"],
        "output_tokens": t["output_tokens"],
        "p95_model_latency_ms": round(t["p95_model_latency_ms"] or 0),
        "tool_error_rate": (t["tool_errors"] / t["tool_calls"]) if t["tool_calls"] else 0.0,
        "agent_escalations": esc["n"],
        "proposals": {k: p[k] for k in ("pending", "approved", "rejected")},
        "approval_rate": (p["approved"] / decided) if decided else None,
        "feedback": {"up": fb["up"], "down": fb["down"]},
    }


def get_policy(doc_id: str, role: str) -> list[dict]:
    """Chunks of one policy that this role may read (empty list if none or not allowed)."""
    with connection() as conn:
        return conn.execute(
            "SELECT heading, body, effective_date, superseded FROM chunks"
            " WHERE doc_id = %s AND %s = ANY(allowed_roles) ORDER BY id",
            (doc_id, role),
        ).fetchall()
