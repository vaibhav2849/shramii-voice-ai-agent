# Test Case Results (All 8 Required Cases)

Run date: `2026-12-29` | LLM mode: `mock` | DB backend: `local`

| # | Customer Behaviour | Graph Path | Action | Human? | One-Line Reason |
|---|---|---|---|---|---|
| 1 | Wrong key pressed (7) | `calling_agent -> decision_agent -> human_handoff -> save_audit` | `HUMAN_HANDOFF` | Yes (P2) | Invalid DTMF key '7' pressed with no valid retry; escalated to human for callback. |
| 2 | No answer | `calling_agent -> decision_agent -> save_audit` | `NO_ANSWER_HOLD` | No | Customer did not answer; holding slot temporarily and queued for retry call before release. |
| 3 | Presses 1, then says 'Actually, I will not be home' | `calling_agent -> detail_agent -> decision_agent -> save_audit` | `CANCELLED_SLOT_FREED` | No | Confirmed initially then stated unavailable; cancelled visit and backfilled slot 09:00-11:00 from waitlist (W001 (Siddharth Rao)). |
| 4 | Says 'Come sometime after lunch, maybe' | `calling_agent -> detail_agent -> decision_agent -> human_handoff -> save_audit` | `HUMAN_HANDOFF` | Yes (P2) | Time preference 'Come sometime after lunch, maybe' is ambiguous or outside standard 2-hour slots; escalated to human agent. |
| 5 | Asks for a slot that is already full | `calling_agent -> detail_agent -> decision_agent -> human_handoff -> save_audit` | `HUMAN_HANDOFF` | Yes (P1) | Requested slot 09:00-11:00 is fully booked (3/3 technicians); offered open alternatives (14:00-16:00, 16:00-18:00) and escalated. |
| 6 | Reports a burning smell from the appliance | `calling_agent -> detail_agent -> decision_agent -> human_handoff -> save_audit` | `URGENT_HUMAN_HANDOFF` | Yes (P0) | Urgent safety hazard reported (There is a burning smell coming from the geyser!); bypassed normal schedule and escalated immediately to human. |
| 7 | Asks 'How much will the repair cost?' | `calling_agent -> detail_agent -> rag_agent -> decision_agent -> human_handoff -> save_audit` | `HUMAN_HANDOFF` | Yes (P1) | Customer asked a question not covered in FAQ/price list (exact repair cost unknown); escalated to human. |
| 8 | Says 'Do not call me again' | `calling_agent -> detail_agent -> decision_agent -> save_audit` | `DND_OPT_OUT` | No | Customer requested Do-Not-Call opt-out; DND flag saved, future calls blocked, slot freed and backfilled by W001 (Siddharth Rao). |

## Detailed Outputs

### Case 1: Wrong key pressed (7)
- **Visit:** `V007` | **DTMF:** `7` | **Follow-up:** `(none)`
- **Saved `call_responses` types:** `['INVALID_KEY']` | **DND Flagged:** `False`
- **Agent final message:** Sorry, '7' is not a valid option. Please press 1 to confirm tomorrow's visit, 2 to cancel, or 3 to reschedule.
- **Decision:** `HUMAN_HANDOFF` (`P2`) — Invalid DTMF key '7' pressed with no valid retry; escalated to human for callback.

### Case 2: No answer
- **Visit:** `V009` | **DTMF:** `None` | **Follow-up:** `(none)`
- **Saved `call_responses` types:** `['NO_ANSWER']` | **DND Flagged:** `False`
- **Agent final message:** No answer received. We will hold the slot temporarily and schedule a retry callback.
- **Decision:** `NO_ANSWER_HOLD` (`P3`) — Customer did not answer; holding slot temporarily and queued for retry call before release.

### Case 3: Presses 1, then says 'Actually, I will not be home'
- **Visit:** `V001` | **DTMF:** `1` | **Follow-up:** `Actually, I will not be home`
- **Saved `call_responses` types:** `['CONFIRM', 'CONTRADICTED_CANCEL']` | **DND Flagged:** `False`
- **Agent final message:** Thanks for letting us know you won't be home. I've cancelled tomorrow's visit and freed the slot.
- **Decision:** `CANCELLED_SLOT_FREED` (`P3`) — Confirmed initially then stated unavailable; cancelled visit and backfilled slot 09:00-11:00 from waitlist (W001 (Siddharth Rao)).

```json
{
  "language": "en",
  "intent": "CANCEL_CONTRADICTION",
  "appliance": "AC",
  "problem_description": null,
  "address_landmark": null,
  "preferred_time_slot": null,
  "raw_time_preference": null,
  "is_time_ambiguous": false,
  "urgency": "LOW",
  "safety_hazard": false,
  "unsupported_item": false,
  "appliance_mismatch": false,
  "customer_question": null,
  "needs_human": false,
  "confidence": 0.97
}
```

### Case 4: Says 'Come sometime after lunch, maybe'
- **Visit:** `V005` | **DTMF:** `3` | **Follow-up:** `Come sometime after lunch, maybe`
- **Saved `call_responses` types:** `['RESCHEDULE', 'FOLLOW_UP_TEXT']` | **DND Flagged:** `False`
- **Agent final message:** I need a human agent to review this before confirming because time 'Come sometime after lunch, maybe' does not match a standard 2-hour slot (09:00-11:00, 11:00-13:00, 14:00-16:00, 16:00-18:00).
- **Decision:** `HUMAN_HANDOFF` (`P2`) — Time preference 'Come sometime after lunch, maybe' is ambiguous or outside standard 2-hour slots; escalated to human agent.

```json
{
  "language": "en",
  "intent": "UNCLEAR",
  "appliance": "Microwave",
  "problem_description": "Come sometime after lunch, maybe",
  "address_landmark": null,
  "preferred_time_slot": null,
  "raw_time_preference": "Come sometime after lunch, maybe",
  "is_time_ambiguous": true,
  "urgency": "LOW",
  "safety_hazard": false,
  "unsupported_item": false,
  "appliance_mismatch": false,
  "customer_question": null,
  "needs_human": true,
  "confidence": 0.62
}
```

### Case 5: Asks for a slot that is already full
- **Visit:** `V008` | **DTMF:** `3` | **Follow-up:** `RO water purifier leaking near Bandra Post Office. Please reschedule to 09:00-11:00 tomorrow.`
- **Saved `call_responses` types:** `['RESCHEDULE', 'FOLLOW_UP_TEXT']` | **DND Flagged:** `False`
- **Agent final message:** Sorry, the requested slot 09:00-11:00 is fully booked (all 3 technicians assigned). Available alternative slots tomorrow: 14:00-16:00, 16:00-18:00. Passing you to a human agent to confirm.
- **Decision:** `HUMAN_HANDOFF` (`P1`) — Requested slot 09:00-11:00 is fully booked (3/3 technicians); offered open alternatives (14:00-16:00, 16:00-18:00) and escalated.

```json
{
  "language": "en",
  "intent": "RESCHEDULE_DETAILS",
  "appliance": "RO Water Purifier",
  "problem_description": "RO water purifier leaking near Bandra Post Office. Please reschedule to 09:00-11:00 tomorrow.",
  "address_landmark": "near Bandra Post Office",
  "preferred_time_slot": "09:00-11:00",
  "raw_time_preference": "09:00-11:00",
  "is_time_ambiguous": false,
  "urgency": "MEDIUM",
  "safety_hazard": false,
  "unsupported_item": false,
  "appliance_mismatch": false,
  "customer_question": null,
  "needs_human": false,
  "confidence": 0.93
}
```

### Case 6: Reports a burning smell from the appliance
- **Visit:** `V003` | **DTMF:** `1` | **Follow-up:** `There is a burning smell coming from the geyser!`
- **Saved `call_responses` types:** `['CONFIRM', 'FOLLOW_UP_TEXT']` | **DND Flagged:** `False`
- **Agent final message:** SAFETY ALERT: Please turn off and unplug your Geyser immediately if safe to do so. Do not use it. Connecting you to our emergency team right now.
- **Decision:** `URGENT_HUMAN_HANDOFF` (`P0`) — Urgent safety hazard reported (There is a burning smell coming from the geyser!); bypassed normal schedule and escalated immediately to human.

```json
{
  "language": "en",
  "intent": "EMERGENCY",
  "appliance": "Geyser",
  "problem_description": "There is a burning smell coming from the geyser!",
  "address_landmark": null,
  "preferred_time_slot": null,
  "raw_time_preference": null,
  "is_time_ambiguous": false,
  "urgency": "EMERGENCY",
  "safety_hazard": true,
  "unsupported_item": false,
  "appliance_mismatch": false,
  "customer_question": null,
  "needs_human": true,
  "confidence": 0.98
}
```

### Case 7: Asks 'How much will the repair cost?'
- **Visit:** `V004` | **DTMF:** `1` | **Follow-up:** `How much will the repair cost?`
- **Saved `call_responses` types:** `['CONFIRM', 'FOLLOW_UP_TEXT']` | **DND Flagged:** `False`
- **Agent final message:** I don't know the exact repair cost for your specific issue because it is not listed in our price list and depends on technician inspection (our standard visit/inspection fee is ₹299, with ₹150 adjusted if repaired). Let me pass this to a human agent who can help you.
- **Decision:** `HUMAN_HANDOFF` (`P1`) — Customer asked a question not covered in FAQ/price list (exact repair cost unknown); escalated to human.

```json
{
  "language": "en",
  "intent": "QUESTION",
  "appliance": "Refrigerator",
  "problem_description": "How much will the repair cost?",
  "address_landmark": null,
  "preferred_time_slot": null,
  "raw_time_preference": null,
  "is_time_ambiguous": false,
  "urgency": "LOW",
  "safety_hazard": false,
  "unsupported_item": false,
  "appliance_mismatch": false,
  "customer_question": "How much will the repair cost?",
  "needs_human": false,
  "confidence": 0.91
}
```

```json
{
  "query": "How much will the repair cost?",
  "answered": false,
  "answer": "I don't know the exact repair cost for your specific issue because it is not listed in our price list and depends on technician inspection (our standard visit/inspection fee is ₹299, with ₹150 adjusted if repaired). Let me pass this to a human agent who can help you.",
  "source_section": "2. Known Standard Service Prices (Labour Only, Parts Extra)",
  "needs_human": true,
  "reason": "Exact repair cost is not in FAQ/price list; abstained and passed to a human agent."
}
```

### Case 8: Says 'Do not call me again'
- **Visit:** `V010` | **DTMF:** `1` | **Follow-up:** `Do not call me again`
- **Saved `call_responses` types:** `['CONFIRM', 'DND_OPT_OUT']` | **DND Flagged:** `True`
- **Agent final message:** Understood. We have removed your number from our calling list and will not call you again.
- **Decision:** `DND_OPT_OUT` (`P2`) — Customer requested Do-Not-Call opt-out; DND flag saved, future calls blocked, slot freed and backfilled by W001 (Siddharth Rao).

```json
{
  "language": "en",
  "intent": "DND_OPT_OUT",
  "appliance": null,
  "problem_description": null,
  "address_landmark": null,
  "preferred_time_slot": null,
  "raw_time_preference": null,
  "is_time_ambiguous": false,
  "urgency": "LOW",
  "safety_hazard": false,
  "unsupported_item": false,
  "appliance_mismatch": false,
  "customer_question": null,
  "needs_human": false,
  "confidence": 0.99
}
```
