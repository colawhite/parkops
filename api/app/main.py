"""FastAPI app. Run from api/:  uvicorn app.main:app --reload"""

import threading
from contextlib import asynccontextmanager

import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from . import agent, db, llm
from .audit import new_request_id
from .auth import DEMO_USERS, User, current_user, require_role
from .config import get_settings
from .schemas import (
    Booking,
    ChatRequest,
    ChatResponse,
    Citation,
    DecisionRequest,
    FeedbackRequest,
    Proposal,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    db.close_pool()


app = FastAPI(title="ParkOps Copilot", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Concurrency cap for model conversations. Rate limiting per user is the next step.
_slots = threading.BoundedSemaphore(4)


@app.get("/health")
def health() -> dict:
    """Liveness plus dependency checks (database, Ollama). The model API is not pinged: it costs."""
    db_ok, ollama_ok = db.ping(), llm.ollama_ok()
    return {"status": "ok" if db_ok and ollama_ok else "degraded", "db": db_ok, "ollama": ollama_ok}


@app.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return {"username": user.username, "role": user.role}


@app.get("/demo-users")
def demo_users() -> list[dict]:
    """Lists demo accounts for the login screen. Remove when SSO replaces demo auth."""
    return [{"username": u.username, "role": u.role} for u in DEMO_USERS.values()]


@app.get("/bookings/{booking_id}", response_model=Booking)
def get_booking(booking_id: str, user: User = Depends(current_user)) -> Booking:
    row = db.get_booking(booking_id)
    if row is None:
        raise HTTPException(404, f"booking {booking_id} not found")
    return Booking(**row)


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, user: User = Depends(current_user)) -> ChatResponse:
    if len(req.message) > get_settings().max_input_chars:
        raise HTTPException(413, "message too long")
    request_id = new_request_id()
    question = f"[Booking {req.booking_id}] {req.message}" if req.booking_id else req.message
    try:
        with _slots:  # at most a few model conversations at once
            result = agent.run_agent(question, user, request_id)
    except llm.ModelUnavailable as e:
        raise HTTPException(
            503, "The assistant is unavailable right now. Please use the manual process."
        ) from e
    except agent.StepLimitReached as e:
        db.write_audit("agent", "step_limit", request_id, {"user": user.username})
        raise HTTPException(
            422, "I couldn't finish this one, so it needs a human. Please ask a supervisor."
        ) from e
    return ChatResponse(
        request_id=request_id,
        answer=result.answer,
        citations=[Citation(doc_id=d) for d in result.citations],
        proposal_id=result.proposal_id,
        policy_silent=result.policy_silent,
        prompt_version=result.prompt_version,
    )


@app.get("/policies/{doc_id}")
def get_policy(doc_id: str, user: User = Depends(current_user)) -> dict:
    """Policy text behind a citation. Role-filtered, so staff get a 404 for supervisor-only docs."""
    chunks = db.get_policy(doc_id, user.role)
    if not chunks:
        raise HTTPException(404, f"policy {doc_id} not found")
    return {"doc_id": doc_id, "superseded": chunks[0]["superseded"], "sections": chunks}


@app.get("/proposals", response_model=list[Proposal])
def list_proposals(
    status: str | None = "pending", user: User = Depends(require_role("supervisor"))
) -> list[Proposal]:
    return [Proposal(**r) for r in db.list_proposals(status)]


@app.post("/proposals/{proposal_id}/decision", response_model=Proposal)
def decide(
    proposal_id: int, req: DecisionRequest, user: User = Depends(require_role("supervisor"))
) -> Proposal:
    """Supervisor decision. Self-approval and double approval are blocked in db.decide_proposal."""
    if req.decision == "edit" and req.amount_cents is None:
        raise HTTPException(422, "amount_cents is required for an edit")
    try:
        row = db.decide_proposal(proposal_id, req.decision, user.username, req.amount_cents)
    except db.ProposalNotFound as e:
        raise HTTPException(404, str(e)) from e
    except db.SelfApproval as e:
        raise HTTPException(403, str(e)) from e
    except db.AlreadyDecided as e:
        raise HTTPException(409, str(e)) from e
    return Proposal(**row)


@app.post("/feedback", status_code=201)
def feedback(req: FeedbackRequest, user: User = Depends(current_user)) -> dict:
    """Save thumbs up/down. A thumbs-down is a candidate eval case: review it weekly."""
    try:
        db.save_feedback(req.request_id, req.rating, req.comment, user.username)
    except psycopg.errors.InvalidTextRepresentation as e:
        raise HTTPException(422, "request_id must be the id returned by /chat") from e
    return {"saved": True}


@app.get("/metrics")
def metrics(user: User = Depends(require_role("supervisor"))) -> dict:
    """Requests, tokens, p95 model latency, tool error rate, escalations, approval rate."""
    return db.metrics()
