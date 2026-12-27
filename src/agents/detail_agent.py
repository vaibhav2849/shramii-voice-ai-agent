"""Task 2 — Detail Agent.

Runs after a customer presses 1 (Confirm) or 3 (Reschedule).
Uses LangChain prompt + structured output to convert free text (or speech-to-text)
in Hindi, Hinglish, or English into `ExtractedRepairDetails` JSON.
"""

from __future__ import annotations

from langchain_core.runnables import Runnable

from db.store import DataStore
from src.schemas import ExtractedRepairDetails, VoiceAgentState


def run_detail_agent(
    state: VoiceAgentState,
    extraction_chain: Runnable,
    store: DataStore,
) -> dict:
    transcript = list(state.get("transcript", []))
    node_history = list(state.get("node_history", [])) + ["detail_agent"]
    follow_up = (state.get("follow_up_text") or "").strip()

    # Optional failure injection used by scripts/run_traces.py to demonstrate a FAILED LangSmith trace.
    if state.get("simulate_failure"):
        raise RuntimeError(
            "Simulated LLM structured output failure: invalid JSON returned by model during detail extraction."
        )

    transcript.append({"role": "customer", "text": follow_up or "<no follow-up text>"})

    raw_result = extraction_chain.invoke(
        {
            "appliance": state.get("appliance") or "",
            "booked_slot": state.get("booked_slot") or "",
            "call_status": state.get("call_status") or "CONFIRM",
            "follow_up_text": follow_up,
        }
    )

    if isinstance(raw_result, ExtractedRepairDetails):
        details = raw_result
    else:
        details = ExtractedRepairDetails.model_validate(raw_result)

    details_dict = details.model_dump()

    # Persist follow-up text response type to PostgreSQL call_responses as well.
    response_type = "FOLLOW_UP_TEXT"
    if details.intent == "CANCEL_CONTRADICTION":
        response_type = "CONTRADICTED_CANCEL"
    elif details.intent == "DND_OPT_OUT":
        response_type = "DND_OPT_OUT"
        store.mark_customer_dnd(state["customer_id"])

    if details.intent == "EMERGENCY":
        reply = (
            f"SAFETY ALERT: Please turn off and unplug your {details.appliance or 'appliance'} immediately "
            "if safe to do so. Do not use it. Connecting you to our emergency team right now."
        )
        next_route = "decision_agent"
    elif details.intent == "DND_OPT_OUT":
        reply = "Understood. We have removed your number from our calling list and will not call you again."
        next_route = "decision_agent"
    elif details.intent == "CANCEL_CONTRADICTION":
        reply = "Thanks for letting us know you won't be home. I've cancelled tomorrow's visit and freed the slot."
        next_route = "decision_agent"
    elif details.customer_question:
        reply = "Let me check our FAQ and price list for that question."
        next_route = "rag_agent"
    elif details.unsupported_item or details.appliance_mismatch or details.is_time_ambiguous:
        issues = []
        if details.unsupported_item:
            issues.append(f"'{details.appliance}' is not a supported home appliance (booked visit is for {state.get('appliance')})")
        elif details.appliance_mismatch:
            issues.append(f"mentioned '{details.appliance}' which differs from your booked {state.get('appliance')}")
        if details.is_time_ambiguous:
            issues.append(f"time '{details.raw_time_preference}' does not match a standard 2-hour slot (09:00-11:00, 11:00-13:00, 14:00-16:00, 16:00-18:00)")
        reply = (
            "I need a human agent to review this before confirming because "
            + " and ".join(issues)
            + "."
        )
        next_route = "decision_agent"
    else:
        reply = (
            f"Got it! Recorded {details.appliance or state.get('appliance')} issue"
            + (f" near {details.address_landmark}" if details.address_landmark else "")
            + (f" for slot {details.preferred_time_slot}." if details.preferred_time_slot else ".")
        )
        next_route = "decision_agent"

    store.record_call_response(
        visit_id=state["visit_id"],
        customer_id=state["customer_id"],
        attempt_no=2,
        dtmf_input=None,
        response_type=response_type,
        raw_message=follow_up,
        agent_reply=reply,
    )
    transcript.append({"role": "agent", "text": reply})

    return {
        "extracted_details": details_dict,
        "detail_reply": reply,
        "next_route": next_route,
        "transcript": transcript,
        "node_history": node_history,
    }
