"""Run the full 10-visit + 4-waitlist simulation for tomorrow.

Usage:
    .venv/bin/python scripts/run_simulation.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.mock_data import (
    CUSTOMERS,
    INITIAL_VISITS,
    SIMULATION_CALL_INPUTS,
    TECHNICIANS,
    WAITING_LIST,
)
from db.store import DataStore, SlotAlreadyBookedError
from src.config import get_settings
from src.graph import build_voice_agent_graph


def main() -> None:
    settings = get_settings()
    store = DataStore(settings, runtime_name="simulation")
    store.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    app = build_voice_agent_graph(settings, store)

    print(f"=== Shramii Voice AI Agent Simulation ({settings.visit_date}) ===")
    print(f"DB backend: {settings.db_backend} | LLM provider: {settings.llm_provider}\n")

    print("--- 1. Processing 10 Booked Visits ---")
    for idx, call in enumerate(SIMULATION_CALL_INPUTS, start=1):
        ctx = store.get_visit_context(call["visit_id"])
        state = {
            "run_id": f"sim-{call['visit_id']}-{idx}",
            "visit_id": ctx["visit_id"],
            "customer_id": ctx["customer_id"],
            "customer_name": ctx["customer_name"],
            "visit_date": ctx["visit_date"],
            "appliance": ctx["appliance"],
            "booked_slot": ctx["booked_slot"],
            "assigned_technician_id": ctx["assigned_technician_id"],
            "customer_do_not_call": ctx["do_not_call"],
            "dtmf_input": call["dtmf"],
            "follow_up_text": call["follow_up"],
            "transcript": [],
            "node_history": [],
        }
        result = app.invoke(state)
        d = result["decision"]
        print(
            f"[{ctx['visit_id']}] {ctx['customer_name']:15s} | DTMF={str(call['dtmf']):4s} | "
            f"Action={d['action']:20s} | Handoff={str(d['human_handoff']):5s} | Reason: {d['reason']}"
        )

    print("\n--- 2. SQL Query: Tomorrow's Final Schedule by Technician ---")
    schedule = store.query_tomorrows_schedule(settings.visit_date)
    print(f"{'Tech':<4} {'Technician':<15} {'Slot':<12} {'Visit':<7} {'Customer':<16} {'Source':<18} {'Status':<12}")
    print("-" * 92)
    for row in schedule:
        print(
            f"{row['technician_id']:<4} {row['technician_name']:<15} {row['time_slot']:<12} "
            f"{row['visit_id']:<7} {row['customer_name']:<16} {row['source_type']:<18} {row['schedule_status']:<12}"
        )

    print("\n--- 3. Double-Booking Constraint Check ---")
    if schedule:
        sample = schedule[0]
        try:
            store.commit_schedule_entry(
                visit_date=settings.visit_date,
                technician_id=sample["technician_id"],
                time_slot=sample["time_slot"],
                visit_id="V-DUP-TEST",
                customer_id="C014",
                source_type="WAITLIST_BACKFILL",
                schedule_status="CONFIRMED",
                appliance="AC",
                landmark="Test",
                decision_reason="Intentional duplicate slot test",
            )
            print("ERROR: Duplicate booking was NOT blocked!")
        except SlotAlreadyBookedError as exc:
            print(f"BLOCKED AS EXPECTED -> {exc}")

    print("\n--- 4. MongoDB Query: Cases Sent to a Human ---")
    handoffs = store.find_human_handoff_logs()
    for doc in handoffs:
        dl = doc["decision_log"]
        print(
            f"  [{dl['priority']}] {doc['visit_id']} | Action={dl['action']} | Reason={dl['reason']}"
        )

    print("\n--- 5. Sample Saved MongoDB Document (First Emergency / Handoff) ---")
    if handoffs:
        print(json.dumps(handoffs[0], indent=2, ensure_ascii=False))

    print("\n--- 6. DND Opt-Out Customers ---")
    for row in store.get_dnd_customers():
        print(f"  {row['customer_id']} | {row['name']} | {row['phone']} | opted_out={row['dnd_updated_at']}")

    store.close()


if __name__ == "__main__":
    main()
