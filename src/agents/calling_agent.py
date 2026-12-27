"""Task 1 — Calling Agent.

Calls the customer with the exact required prompt:
  "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."

Handles and saves EVERY response to PostgreSQL (`call_responses`), including:
- 1 (Confirm)
- 2 (Cancel)
- 3 (Reschedule)
- Wrong key (e.g., 7) with one polite retry
- No answer
- Customer already marked Do-Not-Call (compliance block)
"""

from __future__ import annotations

from db.store import DataStore
from src.schemas import VoiceAgentState

OPENING_PROMPT = "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."


def run_calling_agent(state: VoiceAgentState, store: DataStore) -> dict:
    transcript = list(state.get("transcript", []))
    node_history = list(state.get("node_history", [])) + ["calling_agent"]
    visit_id = state["visit_id"]
    customer_id = state["customer_id"]

    # Compliance guard: never call a customer already on the DND list.
    if state.get("customer_do_not_call"):
        reply = "Skipped outbound call because this customer is on the Do-Not-Call list."
        store.record_call_response(
            visit_id=visit_id,
            customer_id=customer_id,
            attempt_no=1,
            dtmf_input=None,
            response_type="DND_OPT_OUT",
            raw_message="pre-call DND check",
            agent_reply=reply,
        )
        transcript.append({"role": "system", "text": reply})
        return {
            "call_status": "DND_BLOCKED",
            "call_reply": reply,
            "needs_detail_collection": False,
            "next_route": "decision_agent",
            "transcript": transcript,
            "node_history": node_history,
        }

    transcript.append({"role": "agent", "text": OPENING_PROMPT})
    dtmf = state.get("dtmf_input")
    retry_dtmf = state.get("retry_dtmf_input")

    # Helper to process a single DTMF press.
    def _handle_press(key: str | None, attempt: int) -> tuple[str, str, bool]:
        if key is None or str(key).strip() == "":
            reply_msg = "No answer received. We will hold the slot temporarily and schedule a retry callback."
            store.record_call_response(visit_id, customer_id, attempt, None, "NO_ANSWER", None, reply_msg)
            transcript.append({"role": "customer", "dtmf": None, "text": "<no answer>"})
            transcript.append({"role": "agent", "text": reply_msg})
            return "NO_ANSWER", reply_msg, False

        k = str(key).strip()
        transcript.append({"role": "customer", "dtmf": k, "text": k})

        if k == "1":
            reply_msg = (
                "Thank you for confirming tomorrow's visit! Please share your appliance problem, "
                "a nearby landmark, and confirm your preferred time slot (in Hindi or English)."
            )
            store.record_call_response(visit_id, customer_id, attempt, k, "CONFIRM", k, reply_msg)
            transcript.append({"role": "agent", "text": reply_msg})
            return "CONFIRM", reply_msg, True

        if k == "2":
            reply_msg = "Your visit for tomorrow has been cancelled. There is no cancellation fee."
            store.record_call_response(visit_id, customer_id, attempt, k, "CANCEL", k, reply_msg)
            transcript.append({"role": "agent", "text": reply_msg})
            return "CANCEL", reply_msg, False

        if k == "3":
            reply_msg = (
                "Sure, let's reschedule your visit. Please tell us your appliance problem, "
                "a nearby landmark, and your preferred time slot (in Hindi or English)."
            )
            store.record_call_response(visit_id, customer_id, attempt, k, "RESCHEDULE", k, reply_msg)
            transcript.append({"role": "agent", "text": reply_msg})
            return "RESCHEDULE", reply_msg, True

        reply_msg = (
            f"Sorry, '{k}' is not a valid option. "
            "Please press 1 to confirm tomorrow's visit, 2 to cancel, or 3 to reschedule."
        )
        store.record_call_response(visit_id, customer_id, attempt, k, "INVALID_KEY", k, reply_msg)
        transcript.append({"role": "agent", "text": reply_msg})
        return "INVALID_KEY", reply_msg, False

    call_status, reply, needs_details = _handle_press(dtmf, attempt=1)

    # Allow 1 polite retry if customer pressed an invalid key and retry input is available.
    if call_status == "INVALID_KEY" and retry_dtmf is not None:
        call_status, reply, needs_details = _handle_press(retry_dtmf, attempt=2)

    return {
        "call_status": call_status,
        "call_reply": reply,
        "needs_detail_collection": needs_details,
        "next_route": "detail_agent" if needs_details else "decision_agent",
        "transcript": transcript,
        "node_history": node_history,
    }
