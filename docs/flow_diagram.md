# Voice AI Agent — LangGraph Flow Diagram

```mermaid
flowchart TD
    START(["START (Tomorrow's Visit State)"]) --> CALL["calling_agent<br/>Prompt: Press 1 confirm, 2 cancel, 3 reschedule<br/>Saves response + checks DND"]

    CALL -->|"1 (Confirm) or 3 (Reschedule)"| DETAIL["detail_agent<br/>LangChain Prompt + Structured Output<br/>Hindi / Hinglish / English -> JSON"]
    CALL -->|"2 (Cancel), Invalid Key (7),<br/>No Answer, DND Blocked"| DECISION["decision_agent<br/>Checks live technician capacity<br/>Backfills waitlist & adds 1-line reason"]

    DETAIL -->|"Customer asks a question"| RAG["rag_agent<br/>TF-IDF Retriever over FAQ & Price List<br/>Strict grounding / abstention"]
    DETAIL -->|"Emergency, DND, Contradiction,<br/>Ambiguous, or Valid Details"| DECISION

    RAG -->|"Answered or Abstained (needs_human=true)"| DECISION

    DECISION -->|"human_handoff = true<br/>(P0 Burning smell, P1 Full slot / RAG miss,<br/>P2 Ambiguous / Invalid key)"| HANDOFF["human_handoff<br/>Creates prioritized support ticket"]
    DECISION -->|"Auto-handled<br/>(Confirmed, Rescheduled, Cancelled+Backfill,<br/>No-Answer Hold, DND Opt-Out)"| AUDIT["save_audit<br/>Saves transcript, JSON, RAG & decision<br/>to MongoDB call_logs"]

    HANDOFF --> AUDIT
    AUDIT --> END(["END"])
```

## Graph Routing Rules

| Step | Condition | Next Node |
|---|---|---|
| After `calling_agent` | DTMF `1` or `3` | `detail_agent` |
| After `calling_agent` | DTMF `2`, wrong key, no answer, or already DND | `decision_agent` |
| After `detail_agent` | Customer asked a question | `rag_agent` |
| After `detail_agent` | Safety hazard, DND, contradiction, ambiguous, or complete details | `decision_agent` |
| After `rag_agent` | Always | `decision_agent` |
| After `decision_agent` | `decision.human_handoff == true` | `human_handoff` → `save_audit` |
| After `decision_agent` | `decision.human_handoff == false` | `save_audit` |
