"""Task 3 — Decision Agent.

Builds tomorrow's technician schedule in PostgreSQL (`final_schedule`):
- Confirms or reschedules valid visits while NEVER double-booking a technician slot
- Backfills freed slots (from cancels, contradictions, DND opt-outs) from the waiting list
- Routes emergency, ambiguous, full-slot, wrong-key, and RAG-miss cases to human handoff
- Produces a clear one-line `reason` for EVERY choice
"""

from __future__ import annotations

from data.mock_data import TIME_SLOTS
from db.store import DataStore, SlotAlreadyBookedError
from src.schemas import AgentDecision, VoiceAgentState


def _try_backfill_freed_slot(
    store: DataStore,
    visit_date: str,
    technician_id: str,
    freed_slot: str,
) -> str | None:
    techs = {t["technician_id"]: t for t in store.list_technicians()}
    tech = techs.get(technician_id)
    if not tech:
        return None

    candidate = store.pop_best_waitlist_customer(
        visit_date=visit_date,
        freed_slot=freed_slot,
        technician_skills=tech["skills"],
    )
    if not candidate:
        return None

    reason = (
        f"Backfilled freed slot {freed_slot} ({technician_id}) with waitlist customer "
        f"{candidate['customer_name']} ({candidate['waitlist_id']}, priority {candidate['priority_rank']})."
    )
    try:
        store.assign_waitlist_to_freed_slot(
            waitlist_entry=candidate,
            visit_date=visit_date,
            technician_id=technician_id,
            freed_slot=freed_slot,
            reason=reason,
        )
        return f"{candidate['waitlist_id']} ({candidate['customer_name']})"
    except SlotAlreadyBookedError:
        return None


def run_decision_agent(state: VoiceAgentState, store: DataStore) -> dict:
    node_history = list(state.get("node_history", [])) + ["decision_agent"]
    transcript = list(state.get("transcript", []))

    visit_id = state["visit_id"]
    customer_id = state["customer_id"]
    visit_date = state["visit_date"]
    appliance = state["appliance"]
    booked_slot = state["booked_slot"]
    assigned_tech = state["assigned_technician_id"]
    call_status = state.get("call_status", "")
    details = state.get("extracted_details") or {}
    rag = state.get("rag_result") or {}

    landmark = details.get("address_landmark")
    problem = details.get("problem_description")
    intent = details.get("intent")

    # 1. DND opt-out (compliance priority)
    if call_status == "DND_BLOCKED" or intent == "DND_OPT_OUT":
        store.mark_customer_dnd(customer_id)
        store.update_visit(visit_id, status="DND_CANCELLED", landmark=landmark, problem_summary=problem)
        backfilled = _try_backfill_freed_slot(store, visit_date, assigned_tech, booked_slot)
        reason = (
            "Customer requested Do-Not-Call opt-out; DND flag saved, future calls blocked, "
            + (f"slot freed and backfilled by {backfilled}." if backfilled else "and slot released.")
        )
        decision = AgentDecision(
            action="DND_OPT_OUT",
            priority="P2",
            human_handoff=False,
            freed_slot_backfilled_by=backfilled,
            reason=reason,
        )
        final_msg = state.get("detail_reply") or state.get("call_reply") or reason
        return {"decision": decision.model_dump(), "final_message": final_msg, "node_history": node_history, "transcript": transcript}

    # 2. Emergency safety hazard (Test Case 6: burning smell)
    if intent == "EMERGENCY" or details.get("safety_hazard"):
        store.update_visit(visit_id, status="URGENT_HANDOFF", landmark=landmark, problem_summary=problem)
        decision = AgentDecision(
            action="URGENT_HUMAN_HANDOFF",
            priority="P0",
            human_handoff=True,
            reason=f"Urgent safety hazard reported ({problem or 'burning smell'}); bypassed normal schedule and escalated immediately to human.",
        )
        final_msg = state.get("detail_reply") or decision.reason
        return {"decision": decision.model_dump(), "final_message": final_msg, "node_history": node_history, "transcript": transcript}

    # 3. Explicit cancel (DTMF 2) or post-confirmation contradiction (Test Case 3)
    if call_status == "CANCEL" or intent == "CANCEL_CONTRADICTION":
        store.update_visit(visit_id, status="CANCELLED", landmark=landmark, problem_summary=problem)
        backfilled = _try_backfill_freed_slot(store, visit_date, assigned_tech, booked_slot)
        prefix = (
            "Confirmed initially then stated unavailable; cancelled visit"
            if intent == "CANCEL_CONTRADICTION"
            else "Customer pressed 2 to cancel"
        )
        reason = prefix + (f" and backfilled slot {booked_slot} from waitlist ({backfilled})." if backfilled else f" and freed slot {booked_slot}.")
        decision = AgentDecision(
            action="CANCELLED_SLOT_FREED",
            priority="P3",
            human_handoff=False,
            freed_slot_backfilled_by=backfilled,
            reason=reason,
        )
        final_msg = state.get("detail_reply") or state.get("call_reply") or reason
        return {"decision": decision.model_dump(), "final_message": final_msg, "node_history": node_history, "transcript": transcript}

    # 4. Wrong key after retry (Test Case 1)
    if call_status == "INVALID_KEY":
        bad_key = state.get("retry_dtmf_input") or state.get("dtmf_input")
        store.update_visit(visit_id, status="HUMAN_HANDOFF", increment_retry=True)
        decision = AgentDecision(
            action="HUMAN_HANDOFF",
            priority="P2",
            human_handoff=True,
            reason=f"Invalid DTMF key '{bad_key}' pressed with no valid retry; escalated to human for callback.",
        )
        return {"decision": decision.model_dump(), "final_message": state.get("call_reply") or decision.reason, "node_history": node_history, "transcript": transcript}

    # 5. No answer (Test Case 2)
    if call_status == "NO_ANSWER":
        store.update_visit(visit_id, status="NO_ANSWER_HOLD", increment_retry=True)
        decision = AgentDecision(
            action="NO_ANSWER_HOLD",
            priority="P3",
            human_handoff=False,
            assigned_technician_id=assigned_tech,
            assigned_slot=booked_slot,
            reason="Customer did not answer; holding slot temporarily and queued for retry call before release.",
        )
        # Keep slot reserved temporarily in final_schedule so no double-booking happens before retry completes.
        store.commit_schedule_entry(
            visit_date=visit_date,
            technician_id=assigned_tech,
            time_slot=booked_slot,
            visit_id=visit_id,
            customer_id=customer_id,
            source_type="ORIGINAL_BOOKING",
            schedule_status="HOLD_RETRY",
            appliance=appliance,
            landmark=landmark,
            decision_reason=decision.reason,
        )
        return {"decision": decision.model_dump(), "final_message": state.get("call_reply") or decision.reason, "node_history": node_history, "transcript": transcript}

    # 6. RAG abstention / unknown answer (Test Case 7: unknown repair cost)
    if rag and rag.get("needs_human"):
        store.update_visit(visit_id, status="HUMAN_HANDOFF", landmark=landmark, problem_summary=problem)
        decision = AgentDecision(
            action="HUMAN_HANDOFF",
            priority="P1",
            human_handoff=True,
            reason="Customer asked a question not covered in FAQ/price list (exact repair cost unknown); escalated to human.",
        )
        return {"decision": decision.model_dump(), "final_message": rag.get("answer") or decision.reason, "node_history": node_history, "transcript": transcript}

    # 7. Unsupported item, appliance mismatch, OR ambiguous/non-standard time slot -> human handoff!
    if details.get("unsupported_item") or details.get("appliance_mismatch") or details.get("is_time_ambiguous") or intent == "UNCLEAR":
        reasons = []
        if details.get("unsupported_item"):
            reasons.append(f"Unsupported item '{details.get('appliance')}' reported (booked {appliance})")
        elif details.get("appliance_mismatch"):
            reasons.append(f"Appliance mismatch: reported '{details.get('appliance')}' vs booked '{appliance}'")
        if details.get("is_time_ambiguous"):
            raw_time = details.get("raw_time_preference") or state.get("follow_up_text")
            reasons.append(f"Time preference '{raw_time}' is ambiguous or outside standard 2-hour slots")
        if not reasons:
            reasons.append("Follow-up details unclear and require confirmation")
        store.update_visit(visit_id, status="HUMAN_HANDOFF", landmark=landmark, problem_summary=problem)
        decision = AgentDecision(
            action="HUMAN_HANDOFF",
            priority="P2",
            human_handoff=True,
            reason="; ".join(reasons) + "; escalated to human agent.",
        )
        return {"decision": decision.model_dump(), "final_message": state.get("detail_reply") or decision.reason, "node_history": node_history, "transcript": transcript}

    # 8. Confirm or Reschedule with explicit slot -> check live capacity & commit!
    requested_slot = details.get("preferred_time_slot") or booked_slot
    is_reschedule = call_status == "RESCHEDULE" or requested_slot != booked_slot

    available_techs = store.get_available_technicians(
        visit_date=visit_date,
        time_slot=requested_slot,
        appliance=appliance,
        exclude_visit_id=visit_id,
    )

    # Test Case 5: Requested slot is already full (3/3 technicians occupied)!
    if not available_techs:
        alternatives = store.get_open_slots(visit_date, TIME_SLOTS, appliance=appliance)
        alt_text = ", ".join(alternatives) if alternatives else "none left today"
        store.update_visit(visit_id, status="HUMAN_HANDOFF", landmark=landmark, problem_summary=problem)
        msg = (
            f"Sorry, the requested slot {requested_slot} is fully booked (all 3 technicians assigned). "
            f"Available alternative slots tomorrow: {alt_text}. Passing you to a human agent to confirm."
        )
        transcript.append({"role": "agent", "text": msg})
        decision = AgentDecision(
            action="HUMAN_HANDOFF",
            priority="P1",
            human_handoff=True,
            suggested_alternatives=alternatives,
            reason=f"Requested slot {requested_slot} is fully booked (3/3 technicians); offered open alternatives ({alt_text}) and escalated.",
        )
        return {"decision": decision.model_dump(), "final_message": msg, "node_history": node_history, "transcript": transcript}

    # Prefer original technician if still free; otherwise pick best skill-matched free technician.
    chosen_tech = next((t for t in available_techs if t["technician_id"] == assigned_tech), available_techs[0])
    chosen_tech_id = chosen_tech["technician_id"]

    status_label = "RESCHEDULED" if is_reschedule else "CONFIRMED"
    reason = (
        f"Customer rescheduled to open slot {requested_slot} with {chosen_tech['name']} ({chosen_tech_id})."
        if is_reschedule
        else f"Customer confirmed {requested_slot} with {chosen_tech['name']} ({chosen_tech_id}); details saved."
    )

    store.update_visit(visit_id, status=status_label, landmark=landmark, problem_summary=problem)
    try:
        store.commit_schedule_entry(
            visit_date=visit_date,
            technician_id=chosen_tech_id,
            time_slot=requested_slot,
            visit_id=visit_id,
            customer_id=customer_id,
            source_type="ORIGINAL_BOOKING",
            schedule_status=status_label,
            appliance=appliance,
            landmark=landmark,
            decision_reason=reason,
        )
    except SlotAlreadyBookedError:
        alternatives = store.get_open_slots(visit_date, TIME_SLOTS, appliance=appliance)
        decision = AgentDecision(
            action="HUMAN_HANDOFF",
            priority="P1",
            human_handoff=True,
            suggested_alternatives=alternatives,
            reason=f"Concurrent booking conflict blocked slot {requested_slot} via DB UNIQUE constraint; escalated to human.",
        )
        return {"decision": decision.model_dump(), "final_message": decision.reason, "node_history": node_history, "transcript": transcript}

    # If the customer moved away from their original slot, try backfilling the old slot!
    backfilled = None
    if requested_slot != booked_slot:
        backfilled = _try_backfill_freed_slot(store, visit_date, assigned_tech, booked_slot)
        if backfilled:
            reason += f" Old slot {booked_slot} backfilled by {backfilled}."

    decision = AgentDecision(
        action=status_label,
        priority="P3",
        human_handoff=False,
        assigned_technician_id=chosen_tech_id,
        assigned_slot=requested_slot,
        freed_slot_backfilled_by=backfilled,
        reason=reason,
    )
    final_msg = state.get("detail_reply") or reason
    return {"decision": decision.model_dump(), "final_message": final_msg, "node_history": node_history, "transcript": transcript}
