"""Run all 8 required test cases and write docs/test_case_results.{md,json}.

Each test case runs on a freshly seeded database snapshot so results are
deterministic, isolated, and easy to verify during the 20-minute review.

Usage:
    .venv/bin/python scripts/run_test_cases.py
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
    TECHNICIANS,
    TEST_CASES,
    WAITING_LIST,
)
from db.store import DataStore
from src.config import get_settings
from src.graph import build_voice_agent_graph


def main() -> None:
    settings = get_settings()
    results = []

    for tc in TEST_CASES:
        store = DataStore(settings, runtime_name=f"tc_{tc['case_id']}")
        store.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
        app = build_voice_agent_graph(settings, store)

        ctx = store.get_visit_context(tc["visit_id"])
        state = {
            "run_id": f"tc-{tc['case_id']}",
            "visit_id": ctx["visit_id"],
            "customer_id": ctx["customer_id"],
            "customer_name": ctx["customer_name"],
            "visit_date": ctx["visit_date"],
            "appliance": ctx["appliance"],
            "booked_slot": ctx["booked_slot"],
            "assigned_technician_id": ctx["assigned_technician_id"],
            "customer_do_not_call": ctx["do_not_call"],
            "dtmf_input": tc["dtmf"],
            "retry_dtmf_input": tc.get("retry_dtmf"),
            "follow_up_text": tc["follow_up"],
            "transcript": [],
            "node_history": [],
        }

        out = app.invoke(state)
        saved_responses = store.get_call_responses(tc["visit_id"])
        dnd_list = [r["customer_id"] for r in store.get_dnd_customers()]

        record = {
            "case_id": tc["case_id"],
            "name": tc["name"],
            "visit_id": tc["visit_id"],
            "input_dtmf": tc["dtmf"],
            "input_follow_up": tc["follow_up"],
            "node_path": " -> ".join(out["node_history"]),
            "call_status": out["call_status"],
            "decision_action": out["decision"]["action"],
            "priority": out["decision"]["priority"],
            "human_handoff": out["decision"]["human_handoff"],
            "freed_slot_backfilled_by": out["decision"].get("freed_slot_backfilled_by"),
            "suggested_alternatives": out["decision"].get("suggested_alternatives", []),
            "one_line_reason": out["decision"]["reason"],
            "agent_final_message": out["final_message"],
            "extracted_json": out.get("extracted_details"),
            "rag_result": out.get("rag_result"),
            "saved_call_response_types": [r["response_type"] for r in saved_responses],
            "dnd_marked": ctx["customer_id"] in dnd_list,
        }
        results.append(record)
        store.close()

    docs_dir = ROOT / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "test_case_results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    lines = [
        "# Test Case Results (All 8 Required Cases)",
        "",
        f"Run date: `{settings.visit_date}` | LLM mode: `{settings.llm_provider}` | DB backend: `{settings.db_backend}`",
        "",
        "| # | Customer Behaviour | Graph Path | Action | Human? | One-Line Reason |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        human_badge = f"Yes ({r['priority']})" if r["human_handoff"] else "No"
        lines.append(
            f"| {r['case_id']} | {r['name']} | `{r['node_path']}` | `{r['decision_action']}` | {human_badge} | {r['one_line_reason']} |"
        )

    lines.extend(["", "## Detailed Outputs", ""])
    for r in results:
        lines.extend(
            [
                f"### Case {r['case_id']}: {r['name']}",
                f"- **Visit:** `{r['visit_id']}` | **DTMF:** `{r['input_dtmf']}` | **Follow-up:** `{r['input_follow_up'] or '(none)'}`",
                f"- **Saved `call_responses` types:** `{r['saved_call_response_types']}` | **DND Flagged:** `{r['dnd_marked']}`",
                f"- **Agent final message:** {r['agent_final_message']}",
                f"- **Decision:** `{r['decision_action']}` (`{r['priority']}`) — {r['one_line_reason']}",
            ]
        )
        if r["extracted_json"]:
            lines.append("")
            lines.append("```json")
            lines.append(json.dumps(r["extracted_json"], indent=2, ensure_ascii=False))
            lines.append("```")
        if r["rag_result"]:
            lines.append("")
            lines.append("```json")
            lines.append(json.dumps(r["rag_result"], indent=2, ensure_ascii=False))
            lines.append("```")
        lines.append("")

    (docs_dir / "test_case_results.md").write_text("\n".join(lines), encoding="utf-8")

    print("Saved docs/test_case_results.md and docs/test_case_results.json\n")
    for r in results:
        print(f"Case {r['case_id']}: {r['decision_action']:20s} | Human={str(r['human_handoff']):5s} | {r['one_line_reason']}")


if __name__ == "__main__":
    main()
