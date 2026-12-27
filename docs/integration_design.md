# One-Page Integration Design (No Code)

How the Voice AI Agent plugs into an existing home-appliance booking platform.

```mermaid
flowchart LR
    subgraph Platform["Existing Booking Platform"]
        CRON["Evening Scheduler<br/>(6 PM daily)"]
        API["Booking Platform<br/>REST API"]
        CRM["Human Support Queue<br/>(Zendesk / Freshdesk)"]
    end

    subgraph Voice["Voice AI Orchestrator (LangGraph)"]
        TW["Telephony Provider<br/>(Twilio / Exotel)"]
        GW["FastAPI Webhook<br/>Gateway + Idempotency"]
        LG["LangGraph Service<br/>(Calling -> Detail -> RAG -> Decision)"]
        LS["LangSmith Tracing<br/>& Alerts"]
    end

    subgraph Data["Data Layer"]
        PG[("PostgreSQL<br/>visits, schedules, DND<br/>UNIQUE(tech,date,slot)")]
        MG[("MongoDB<br/>transcripts, JSON,<br/>decision logs")]
        DLQ[("Retry Queue / DLQ<br/>(SQS / Redis)")]
    end

    CRON -->|"1. POST /campaigns/confirm"| GW
    GW -->|"2. Check DND & trigger call"| TW
    TW -->|"3. Webhook: DTMF / STT / No-Answer"| GW
    GW -->|"4. Run state graph"| LG
    LG <-->|"5. Atomic slot check & lock"| PG
    LG -->|"6. Append call log"| MG
    LG -->|"7. Trace spans & errors"| LS
    LG -->|"8a. PATCH /bookings/{id}"| API
    LG -->|"8b. POST /tickets/escalate"| CRM
    GW -.->|"On timeout / 5xx"| DLQ
    DLQ -.->|"Backoff retry (max 3)"| GW
```

## 1. APIs (Internal & Platform)

| Endpoint | Direction | Purpose |
|---|---|---|
| `POST /api/v1/campaigns/confirm` | Booking Platform → Voice AI | Triggers evening confirmation batch for tomorrow's booked visits (`visit_date`, list of `visit_id`). |
| `GET /api/v1/slots/availability?date=&appliance=` | Voice AI → Booking Platform | Reads live technician capacity before confirming or offering alternative slots. |
| `PATCH /api/v1/bookings/{visit_id}` | Voice AI → Booking Platform | Writes final status (`CONFIRMED`, `RESCHEDULED`, `CANCELLED`, `DND_CANCELLED`) with `Idempotency-Key`. |
| `POST /api/v1/tickets/escalate` | Voice AI → Human Support CRM | Opens prioritized handoff ticket (`P0` safety hazard, `P1` full slot / RAG miss, `P2` ambiguous / wrong key). |

## 2. Webhooks (Telephony → Voice AI)

| Webhook | Event | Handling |
|---|---|---|
| `POST /webhooks/telephony/dtmf` | Customer presses key (`1`, `2`, `3`, wrong key) | Validates provider signature, deduplicates by `call_sid + event_id`, advances `calling_agent`. |
| `POST /webhooks/telephony/transcript` | Speech-to-text / free-text reply (Hindi or English) | Runs `detail_agent` (structured JSON) and optional `rag_agent`. |
| `POST /webhooks/telephony/status` | `no-answer`, `busy`, `failed`, `completed` | Logs response in `call_responses`, holds slot and schedules retry (max 2 attempts before slot release). |

## 3. Database Tables (Single Source of Truth)

- **PostgreSQL (transactional state):** `customers` (`do_not_call` flag), `technicians`, `visits`, `waiting_list`, `call_responses`, `final_schedule` with **`UNIQUE (technician_id, visit_date, time_slot)`** preventing double-booking even under concurrent webhooks.
- **MongoDB (flexible audit logs):** `call_logs` collection storing full transcript, extracted bilingual JSON, RAG citations, LangSmith `trace_id`, and `decision_log` (indexed on `decision_log.human_handoff` + `decision_log.priority`).

## 4. Failure Handling & Guardrails

- **Idempotency & Retries:** Every webhook uses `call_sid + attempt_no` as an idempotency key. Transient API/LLM timeouts go to a Dead-Letter Queue (SQS/Redis) with exponential backoff (3 retries: 1m, 5m, 15m).
- **Double-Booking Race Condition:** Wrapped in a PostgreSQL transaction; if two customers grab the same slot simultaneously, `UNIQUE` violation triggers an automatic fallback offering the next open slot or creating a `P1` human ticket.
- **LLM / RAG Failure:** Schema validation failure or RAG low confidence never invents a slot or price — it fails safe to `HUMAN_HANDOFF` and emits an alert in LangSmith.
- **Compliance & Safety:** DND opt-out (`do_not_call = TRUE`) is checked before every outbound dial and retry; emergency keywords (`burning smell`, `smoke`, `spark`) bypass scheduling and fire an immediate `P0` human alert.
