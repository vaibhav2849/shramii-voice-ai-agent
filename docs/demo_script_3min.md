# 3-Minute Demo Video Script

Record your screen (with audio narration) using QuickTime / OBS / Loom. Keep it crisp and paced around **2:50 – 3:00**.

## 0:00 – 0:25 | Intro & Architecture (25 sec)
- Show `docs/flow_diagram.md` (or rendered Mermaid diagram in GitHub/VS Code).
- Say: *"Hi, I built a Voice AI Agent for home appliance repair confirmations using LangGraph, LangChain, RAG, PostgreSQL, and MongoDB. It calls tomorrow's 10 booked visits, collects Hindi or English details into structured JSON, handles safety and ambiguity edge cases, and builds a conflict-free schedule for 3 technicians plus a 4-customer waitlist."*

## 0:25 – 1:10 | Full Simulation + Database Queries (45 sec)
- Run:
  ```bash
  .venv/bin/python scripts/run_simulation.py
  ```
- Point out on screen:
  1. All **10 visits** processed with one-line reasons (confirm, cancel + waitlist backfill, Hindi extraction, burning smell P0 escalation, wrong key `7`, no answer, unknown price RAG miss, DND opt-out).
  2. **PostgreSQL demo query:** Tomorrow's schedule ordered by technician (`T1`, `T2`, `T3`).
  3. **Double-booking constraint proof:** `BLOCKED AS EXPECTED -> Double-booking blocked...` (`UNIQUE (technician_id, visit_date, time_slot)`).
  4. **MongoDB demo:** Sample saved document + query finding all cases sent to a human (`decision_log.human_handoff: true`).

## 1:10 – 1:55 | Live Interactive Call (45 sec)
- Run:
  ```bash
  .venv/bin/python scripts/interactive_cli.py
  ```
- Demo one live case — e.g. press `1`, then paste Hindi:
  `फ्रिज से बहुत आवाज़ आ रही है। शिव मंदिर के पास, 11 से 1 बजे ठीक है।`
- Highlight the extracted JSON (`language: "hi"`, `preferred_time_slot: "11:00-13:00"`) and the agent decision.

## 1:55 – 2:30 | All 8 Test Cases & Traces (35 sec)
- Open `docs/test_case_results.md` and scroll through the summary table (Cases 1–8).
- Highlight:
  - Case 3: Confirm → "Actually, I will not be home" → freed slot backfilled from waitlist.
  - Case 6: Burning smell → safety alert + P0 emergency handoff.
  - Case 7: Repair cost → RAG abstains honestly, quotes only ₹299 visit fee, escalates to human.
- Briefly show `docs/traces/successful_trace.json` and `docs/traces/failed_trace.json` (or live LangSmith UI URLs if you added your API key!).

## 2:30 – 3:00 | Integration Design & Wrap-up (30 sec)
- Open `docs/integration_design.html` in a browser.
- Walk through the 3 zones: Existing Booking Platform → Voice AI Service (Twilio/Exotel + LangGraph + LangSmith) → Postgres/Mongo/DLQ.
- Mention: *"All 12 pytest checks pass, and I've included 10 Hindi/English fine-tuning JSONL examples in `data/finetuning_samples.jsonl`. Thanks for watching!"*
