# 20-Minute Review Guide (Cheat Sheet)

Read this for 10 minutes before your interview — it covers **every component and likely follow-up question**.

## Quick Pitch (First 2 Minutes)
> "The system models a home appliance repair service confirming 10 tomorrow visits across 3 technicians with 4 waitlist customers. I built a **LangGraph `StateGraph`** with three core agents (`calling_agent`, `detail_agent`, `decision_agent`), a **RAG node** over a local FAQ/price list, a **human handoff node**, and dual storage: **PostgreSQL** for relational schedules with a `UNIQUE (technician_id, visit_date, time_slot)` constraint, and **MongoDB** for nested transcripts and decision logs."

## Code Walkthrough Map (5 Minutes)
1. **`src/schemas.py`** — Pydantic models (`ExtractedRepairDetails`, `RAGAnswer`, `AgentDecision`) and `VoiceAgentState` (`TypedDict`). Everything passes typed state.
2. **`src/graph.py`** — The LangGraph wiring: `START -> calling_agent -> detail_agent -> rag_agent -> decision_agent -> human_handoff -> save_audit -> END`, with 3 conditional edge functions.
3. **`src/agents/calling_agent.py`** — Exact prompt, handles `1`, `2`, `3`, wrong key (with 1 retry), no answer, and pre-call DND check. Saves every attempt to `call_responses`.
4. **`src/llm.py` + `src/agents/detail_agent.py`** — Uses LangChain `ChatPromptTemplate` piped into either real `ChatOpenAI`/`ChatGoogleGenerativeAI.with_structured_output()` or an offline `RunnableLambda` simulator (`LLM_PROVIDER=mock`) so the repo runs free out-of-the-box.
5. **`src/rag.py`** — Splits `data/faq_price_list.md` into section `Document`s, retrieves via TF-IDF cosine similarity (`BaseRetriever`), and **abstains safely** when an exact repair cost isn't listed.
6. **`src/agents/decision_agent.py`** — Checks priority in strict order: **DND → Emergency (P0) → Cancel/Contradiction (+ waitlist backfill) → Wrong key → No answer → RAG miss → Ambiguous time → Live capacity check → Commit**.
7. **`db/postgres_schema.sql` + `db/store.py`** — Same SQL schema & `UNIQUE` constraint works in real PostgreSQL (`docker compose up -d`, `DB_BACKEND=real`) and local SQLite simulation (`DB_BACKEND=local`).

## Likely Interview Questions & Crisp Answers

### 1. Why use LangGraph instead of a simple `if/else` script?
Because agent workflows need **explicit shared state, conditional routing, branching to RAG or human handoff, and observability per node**. With LangGraph, every step is inspectable in LangSmith and easy to extend (for example, adding a retry loop or a live human-in-the-loop `interrupt()` checkpoint).

### 2. Why BOTH PostgreSQL AND MongoDB?
- **PostgreSQL** holds **structured, transactional data** that requires foreign keys and strict constraints: `customers`, `technicians`, `visits`, `waiting_list`, `call_responses`, `final_schedule`. Most importantly, `UNIQUE (technician_id, visit_date, time_slot)` prevents double-booking at the database level.
- **MongoDB** holds **nested, flexible, append-only logs**: full multi-turn transcripts, extracted bilingual JSON, RAG source citations, and agent decision logs. As we add new extraction fields or languages, old logs stay valid without schema migrations.

### 3. How do you guarantee the same technician slot cannot be booked twice?
Two layers:
1. Application check: `get_available_technicians()` checks both `final_schedule` and active `visits` before picking a tech.
2. **Database hard guarantee:** `CONSTRAINT uq_technician_date_slot UNIQUE (technician_id, visit_date, time_slot)` on `final_schedule`. Even if two webhooks race simultaneously, Postgres rejects the second insert (`UniqueViolation`), which `DataStore` turns into `SlotAlreadyBookedError` and routes to alternatives / human handoff.

### 4. Why does RAG say "I don't know" for "How much will the repair cost?"
In `data/faq_price_list.md`, we list standard inspection fees (₹299) and fixed services (AC gas refill ₹2,500), **not** repair quotes for undiagnosed faults (motor/PCB/compressor). Making up a price would hurt customer trust. So our RAG returns `answered=False, needs_human=True`, shares only the known ₹299 visit fee, and passes the case to a human.

### 5. What happens in Case 3 ("Presses 1, then says 'Actually, I will not be home'")?
We never trust just the DTMF key! `calling_agent` records `CONFIRM` (`call_responses` row #1), then `detail_agent` reads the follow-up message, detects `CANCEL_CONTRADICTION` (`call_responses` row #2), and `decision_agent` cancels the visit, frees the slot, and automatically backfills it from `waiting_list` ordered by `priority_rank` and technician skill match.

### 6. How would you upgrade this from text simulation to real production voice?
1. Replace `interactive_cli.py` input with Twilio/Exotel webhooks (`dtmf`, `transcript`, `status`).
2. Add STT/TTS (e.g., Deepgram/Whisper for Hindi+English ASR, ElevenLabs/Sarvam for natural TTS).
3. Switch `LLM_PROVIDER=openai` (or `gemini`) and `DB_BACKEND=real` (Postgres + Mongo).
4. Add a FastAPI gateway with webhook signature verification, idempotency keys (`call_sid + event_id`), and an SQS/Redis retry queue.
5. Fine-tune a small fast model (e.g., GPT-4o-mini or Llama/Qwen) on a larger version of `data/finetuning_samples.jsonl` to cut Hindi extraction latency and cost.

### 7. What's the difference between the successful and failed traces?
- **Successful (`docs/traces/successful_trace.json`)**: Runs `calling_agent -> detail_agent (Hindi extraction) -> decision_agent -> save_audit`, commits `V004` to `11:00-13:00` with `T1`.
- **Failed (`docs/traces/failed_trace.json`)**: Simulates a malformed structured-output failure inside `detail_agent`, showing the exact failing span and error message — proving why observability and fail-safe human escalation matter.

### 8. Limitations / honest trade-offs (great to mention proactively!)
- Local default uses `LLM_PROVIDER=mock` and `DB_BACKEND=local` (SQLite + JSON file) so evaluators can run everything free with zero setup; real OpenAI/Gemini + Postgres + MongoDB + LangSmith Cloud are already wired behind `.env`.
- The offline TF-IDF retriever works well for a short FAQ; in production with hundreds of docs, I would swap it for dense embeddings (`OpenAIEmbeddings` / `bge-m3`) in pgvector or Qdrant.
- Telephony is simulated via CLI/scripts instead of calling real numbers.
