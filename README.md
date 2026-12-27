# Shramii AI/ML Intern Assignment — Voice AI Agent

A clean, modular Voice AI Agent system that confirms tomorrow's **10 home appliance repair visits** across **3 technicians** and a **4-customer waiting list**, collects repair details in **Hindi, Hinglish, or English**, answers FAQ questions with **grounded RAG**, and decides the final schedule with a **one-line reason** for every choice.

---

## Quick Start (Runs Offline in 30 Seconds — Zero API Keys Required)

```bash
cd shramii-voice-ai-agent
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env

# 1. Run full 10-visit + 4-waitlist simulation (shows SQL schedule, Mongo query, & double-booking proof)
python scripts/run_simulation.py

# 2. Run all 8 required test cases (generates docs/test_case_results.{md,json})
python scripts/run_test_cases.py

# 3. Generate 1 successful + 1 failed LangGraph trace (docs/traces/*.json)
python scripts/run_traces.py

# 4. Run automated test suite
pytest -v

# 5. Try the interactive text simulator (great for recording the 3-min demo video)
python scripts/interactive_cli.py
```

### Switching to Live PostgreSQL, MongoDB, LLM & LangSmith

Everything works out-of-the-box in local simulation mode (`LLM_PROVIDER=mock`, `DB_BACKEND=local`). To run against **real services**:

1. **PostgreSQL + MongoDB:**
   ```bash
   docker compose up -d
   # Set in .env: DB_BACKEND=real
   python scripts/run_simulation.py
   # Inspect Postgres / Mongo directly:
   psql postgresql://shramii:shramii_pass@localhost:5432/shramii_repair -f db/postgres_queries.sql
   mongosh mongodb://localhost:27017/shramii_repair db/mongo_queries.js
   ```
2. **Real LLM (OpenAI or Gemini via LangChain):**
   Set `LLM_PROVIDER=openai` + `OPENAI_API_KEY=...` (or `LLM_PROVIDER=gemini` + `GOOGLE_API_KEY=...`) in `.env`.
3. **LangSmith Cloud Traces:**
   Set `LANGCHAIN_TRACING_V2=true`, `LANGCHAIN_API_KEY=...`, `LANGCHAIN_PROJECT=shramii-voice-ai-agent` in `.env`, then re-run `python scripts/run_traces.py` to publish live shareable trace URLs.

---

## Why PostgreSQL AND MongoDB?

| Database | Stored Data | Why This Database? |
|---|---|---|
| **PostgreSQL** | `customers`, `technicians`, `visits`, `waiting_list`, `call_responses`, `final_schedule` | **Structured, transactional, relational data.** Needs foreign keys, strict `CHECK` constraints, DND flag consistency, and ACID updates when freeing/backfilling slots. |
| **MongoDB** | `call_logs` (full transcript, extracted Hindi/English JSON, RAG citations, decision logs) | **Flexible, nested, append-only records.** Transcripts vary in length and extracted JSON schemas evolve over time (new languages, fields, confidence metadata) without risky SQL migrations. |

### Double-Booking Prevention

A technician can **never** be assigned twice to the same date and slot because of **two layers**:
1. Application pre-check in `DataStore.get_available_technicians()`.
2. Database-level constraint on `final_schedule` (`db/postgres_schema.sql`):
   ```sql
   CONSTRAINT uq_technician_date_slot UNIQUE (technician_id, visit_date, time_slot)
   ```
Both `scripts/run_simulation.py` and `tests/test_pipeline.py` prove that attempting a duplicate booking raises `SlotAlreadyBookedError`.

---

## Project Structure

```text
shramii-voice-ai-agent/
├── data/
│   ├── mock_data.py               # 10 visits, 3 techs, 4 waitlist, 8 test cases
│   ├── faq_price_list.md          # Short FAQ & price list for RAG
│   └── finetuning_samples.jsonl   # 10 Hindi/Hinglish/English -> JSON training examples
├── db/
│   ├── postgres_schema.sql        # Relational schema + UNIQUE slot constraint + DND flag
│   ├── postgres_queries.sql       # Demo query: tomorrow's schedule by technician
│   ├── mongo_queries.js           # Sample saved doc + query for human handoff cases
│   └── store.py                   # Unified DB adapter (real Postgres+Mongo or local fallback)
├── src/
│   ├── config.py                  # Settings from .env
│   ├── schemas.py                 # Pydantic schemas + LangGraph VoiceAgentState
│   ├── llm.py                     # LangChain prompt + structured output (OpenAI/Gemini/Mock)
│   ├── rag.py                     # LangChain BaseRetriever over FAQ with safe abstention
│   ├── agents/
│   │   ├── calling_agent.py       # Task 1: Prompt, DTMF 1/2/3/wrong/no-answer, DND check
│   │   ├── detail_agent.py        # Task 2: Hindi/English text -> structured JSON
│   │   └── decision_agent.py      # Task 3: Schedule builder, waitlist backfill, human routing
│   └── graph.py                   # LangGraph StateGraph wiring all nodes & conditional edges
├── scripts/
│   ├── run_simulation.py          # Full 10-visit + 4-waitlist run + DB demos
│   ├── run_test_cases.py          # Runs all 8 required test cases -> docs/test_case_results.md
│   ├── run_traces.py              # Generates 1 successful + 1 failed trace
│   └── interactive_cli.py         # Interactive call simulator for the 3-min demo video
├── tests/
│   └── test_pipeline.py           # 12 pytest tests covering all cases, RAG, & constraints
├── docs/
│   ├── flow_diagram.md            # Mermaid LangGraph flow diagram
│   ├── integration_design.md      # Task 4: One-page integration design (markdown)
│   ├── integration_design.html    # Task 4: One-page visual printable diagram (PDF-ready)
│   ├── test_case_results.md       # Generated results for all 8 test cases
│   ├── traces/                    # successful_trace.json & failed_trace.json
│   ├── demo_script_3min.md        # Script for recording the 3-min demo video
│   └── review_guide_20min.md      # Prep guide to explain every part in the 20-min review
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

---

## Assignment Checklist

- [x] **Calling agent:** `"Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."`, replies to all options, saves every response including wrong key and no answer.
- [x] **Detail agent:** Collects appliance problem, landmark, preferred slot in **Hindi / Hinglish / English** → structured JSON.
- [x] **Decision agent:** Builds tomorrow's schedule, fills freed slots from waitlist, escalates unclear/urgent cases, provides a one-line reason for every choice.
- [x] **Integration design (no code):** One-page diagram & notes (`docs/integration_design.md` + `docs/integration_design.html`).
- [x] **Required tools:** LangGraph, LangChain (prompts + structured output), RAG (with honest abstention), LangSmith tracing.
- [x] **Databases:** PostgreSQL schema + schedule query + double-booking `UNIQUE` constraint; MongoDB sample doc + human handoff query.
- [x] **8 test cases:** All verified automatically in `tests/test_pipeline.py` and exported to `docs/test_case_results.md`.
- [x] **Fine-tuning data:** 10 Hindi/Hinglish/English JSONL samples in `data/finetuning_samples.jsonl`.
- [x] **Traces:** `docs/traces/successful_trace.json` and `docs/traces/failed_trace.json` (plus one-command LangSmith Cloud upload when API key is set).
