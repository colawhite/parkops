"""Pydantic request/response models for the HTTP API and the agent tools."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["staff", "supervisor"]


# ---------- HTTP ----------
class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    booking_id: str | None = Field(default=None, max_length=32)
    # TODO: conversation id / history if you support multi-turn chats


class Citation(BaseModel):
    doc_id: str
    heading: str | None = None


class ChatResponse(BaseModel):
    request_id: str
    answer: str
    citations: list[Citation] = []
    proposal_id: int | None = None
    policy_silent: bool = False  # true when no policy covers the question
    prompt_version: str


class Booking(BaseModel):
    id: str
    guest_name: str
    visit_date: date
    amount_cents: int
    status: str


class Proposal(BaseModel):
    id: int
    booking_id: str
    amount_cents: int
    reason: str
    citations: list[str]
    status: Literal["pending", "approved", "rejected"]
    created_by: str
    decided_by: str | None = None
    created_at: datetime


class DecisionRequest(BaseModel):
    decision: Literal["approve", "reject", "edit"]
    amount_cents: int | None = Field(default=None, ge=0)  # required when decision == "edit"
    note: str | None = Field(default=None, max_length=1000)
    idempotency_key: str = Field(min_length=8, max_length=64)


class FeedbackRequest(BaseModel):
    request_id: str
    rating: Literal[-1, 1]
    comment: str | None = Field(default=None, max_length=2000)


# ---------- Agent tool arguments (TOOL_ARGS in agent.py) ----------
class SearchPoliciesArgs(BaseModel):
    query: str = Field(min_length=2, max_length=500)


class GetBookingArgs(BaseModel):
    booking_id: str = Field(pattern=r"^B\d{3,6}$")


class ProposeCompensationArgs(BaseModel):
    booking_id: str = Field(pattern=r"^B\d{3,6}$")
    amount_cents: int = Field(gt=0)
    reason: str = Field(min_length=5, max_length=1000)
    citations: list[str] = Field(min_length=1)


class EscalateArgs(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)
