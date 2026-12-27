"""Pydantic schemas and LangGraph state definition.

Using strict Pydantic schemas guarantees that:
1. LangChain structured output returns valid JSON every time.
2. Fine-tuning JSONL samples follow the exact same structure.
3. Every LangGraph node reads and writes strongly typed fields.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field

Language = Literal["en", "hi", "hinglish"]
Intent = Literal[
    "CONFIRM_DETAILS",
    "RESCHEDULE_DETAILS",
    "CANCEL_CONTRADICTION",
    "QUESTION",
    "EMERGENCY",
    "DND_OPT_OUT",
    "UNCLEAR",
]
Urgency = Literal["LOW", "MEDIUM", "HIGH", "EMERGENCY"]
TimeSlot = Literal["09:00-11:00", "11:00-13:00", "14:00-16:00", "16:00-18:00"]


class ExtractedRepairDetails(BaseModel):
    """Structured JSON produced by the Detail Agent from Hindi or English text."""

    language: Language = Field(description="Detected customer language: en, hi, or hinglish.")
    intent: Intent = Field(description="Primary intent of the customer's follow-up message.")
    appliance: str | None = Field(default=None, description="Normalized appliance name (e.g., AC, Washing Machine, Geyser).")
    problem_description: str | None = Field(default=None, description="Short normalized English summary of the appliance issue.")
    address_landmark: str | None = Field(default=None, description="Nearby landmark mentioned by the customer.")
    preferred_time_slot: TimeSlot | None = Field(default=None, description="Canonical 2-hour slot if explicitly clear; otherwise null.")
    raw_time_preference: str | None = Field(default=None, description="Exact time phrasing spoken/typed by customer.")
    is_time_ambiguous: bool = Field(default=False, description="True if time preference is vague (e.g., 'after lunch, maybe').")
    urgency: Urgency = Field(default="MEDIUM", description="Urgency level; EMERGENCY for smoke/burning smell/sparks/shock.")
    safety_hazard: bool = Field(default=False, description="True if customer reports fire, smoke, burning smell, sparks, or shock.")
    unsupported_item: bool = Field(default=False, description="True if the reported item is not a serviced home appliance (e.g., door/darwaja, furniture, vehicle).")
    appliance_mismatch: bool = Field(default=False, description="True if the mentioned appliance/item differs from the booked visit appliance.")
    customer_question: str | None = Field(default=None, description="Question asked by customer that should go to RAG.")
    needs_human: bool = Field(default=False, description="True if ambiguous, emergency, mismatch, unsupported item, or outside bot capability.")
    confidence: float = Field(default=0.85, ge=0.0, le=1.0, description="Extraction confidence between 0 and 1.")


class RAGAnswer(BaseModel):
    """Result returned by the RAG FAQ/Price List retriever."""

    query: str
    answered: bool = Field(description="True only if the FAQ explicitly contains the exact answer.")
    answer: str
    source_section: str | None = None
    needs_human: bool = False
    reason: str


class AgentDecision(BaseModel):
    """Final scheduling / routing decision made by the Decision Agent."""

    action: Literal[
        "CONFIRMED",
        "RESCHEDULED",
        "CANCELLED_SLOT_FREED",
        "NO_ANSWER_HOLD",
        "HUMAN_HANDOFF",
        "URGENT_HUMAN_HANDOFF",
        "DND_OPT_OUT",
    ]
    priority: Literal["P0", "P1", "P2", "P3"] = "P3"
    human_handoff: bool = False
    assigned_technician_id: str | None = None
    assigned_slot: str | None = None
    freed_slot_backfilled_by: str | None = None
    suggested_alternatives: list[str] = Field(default_factory=list)
    reason: str = Field(description="One-line plain-English reason for this choice.")


class VoiceAgentState(TypedDict, total=False):
    """Shared state passed across all nodes in the LangGraph StateGraph."""

    # Input identifiers & context
    run_id: str
    visit_id: str
    customer_id: str
    customer_name: str
    visit_date: str
    appliance: str
    booked_slot: str
    assigned_technician_id: str
    customer_do_not_call: bool

    # Simulated call inputs
    dtmf_input: str | None
    retry_dtmf_input: str | None
    follow_up_text: str

    # Calling Agent outputs
    call_status: str  # CONFIRM, CANCEL, RESCHEDULE, INVALID_KEY, NO_ANSWER, DND_BLOCKED
    call_reply: str
    needs_detail_collection: bool
    next_route: str

    # Detail Agent outputs
    extracted_details: dict[str, Any] | None
    detail_reply: str

    # RAG Agent outputs
    rag_result: dict[str, Any] | None

    # Decision Agent outputs
    decision: dict[str, Any] | None
    final_message: str

    # Audit trail saved to MongoDB
    transcript: list[dict[str, Any]]
    node_history: list[str]
    simulate_failure: bool
