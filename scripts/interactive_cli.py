"""Interactive text simulator — great for recording the 3-minute demo video!

Usage:
    .venv/bin/python scripts/interactive_cli.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.mock_data import CUSTOMERS, INITIAL_VISITS, TECHNICIANS, WAITING_LIST
from db.store import DataStore
from src.agents.calling_agent import OPENING_PROMPT
from src.config import get_settings
from src.graph import build_voice_agent_graph


def main() -> None:
    settings = get_settings()
    store = DataStore(settings, runtime_name="interactive")
    store.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    app = build_voice_agent_graph(settings, store)

    print("=== Shramii Voice AI Agent — Interactive Demo ===")
    print("Available visits: V001..V010 (default: V001, AC @ 09:00-11:00)")
    visit_id = (input("Visit ID [V001]: ").strip() or "V001").upper()
    ctx = store.get_visit_context(visit_id)

    print(f"\nCalling {ctx['customer_name']} ({ctx['appliance']}, booked {ctx['booked_slot']})...")
    print(f"Agent: {OPENING_PROMPT}")
    dtmf = input("Your keypress (1/2/3/7/blank for no answer): ").strip() or None

    follow_up = ""
    if dtmf in ("1", "3"):
        print("\nAgent: Please share the appliance problem, landmark, and preferred slot (Hindi or English).")
        follow_up = input("Your reply: ").strip()

    result = app.invoke(
        {
            "run_id": f"interactive-{visit_id}",
            "visit_id": ctx["visit_id"],
            "customer_id": ctx["customer_id"],
            "customer_name": ctx["customer_name"],
            "visit_date": ctx["visit_date"],
            "appliance": ctx["appliance"],
            "booked_slot": ctx["booked_slot"],
            "assigned_technician_id": ctx["assigned_technician_id"],
            "customer_do_not_call": ctx["do_not_call"],
            "dtmf_input": dtmf,
            "follow_up_text": follow_up,
            "transcript": [],
            "node_history": [],
        }
    )

    print("\n--- Final Output ---")
    print("Graph path:", " -> ".join(result["node_history"]))
    print("Agent says:", result["final_message"])
    if result.get("extracted_details"):
        print("\nExtracted JSON:")
        print(json.dumps(result["extracted_details"], indent=2, ensure_ascii=False))
    if result.get("rag_result"):
        print("\nRAG Result:")
        print(json.dumps(result["rag_result"], indent=2, ensure_ascii=False))
    print("\nDecision:")
    print(json.dumps(result["decision"], indent=2, ensure_ascii=False))
    store.close()


if __name__ == "__main__":
    main()
