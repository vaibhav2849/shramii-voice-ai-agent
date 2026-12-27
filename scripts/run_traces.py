"""Generate 1 successful trace and 1 failed trace for LangSmith.

- Always exports full span-level JSON traces to `docs/traces/successful_trace.json`
  and `docs/traces/failed_trace.json` via a LangChain `BaseCallbackHandler`.
- When `LANGCHAIN_TRACING_V2=true` and `LANGCHAIN_API_KEY` are set in `.env`,
  the exact same runs are automatically uploaded to LangSmith Cloud!

Usage:
    .venv/bin/python scripts/run_traces.py
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.mock_data import CUSTOMERS, INITIAL_VISITS, TECHNICIANS, WAITING_LIST
from db.store import DataStore
from src.config import get_settings
from src.graph import build_voice_agent_graph


class LocalSpanTracer(BaseCallbackHandler):
    """Records LangChain/LangGraph spans in a LangSmith-style tree format."""

    def __init__(self, trace_name: str) -> None:
        self.trace_id = f"trace-{uuid.uuid4().hex[:12]}"
        self.trace_name = trace_name
        self.runs: dict[str, dict[str, Any]] = {}
        self.order: list[str] = []

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def on_chain_start(self, serialized: dict[str, Any], inputs: dict[str, Any], *, run_id: uuid.UUID, parent_run_id: uuid.UUID | None = None, name: str | None = None, **kwargs: Any) -> None:
        rid = str(run_id)
        span_name = name or (serialized or {}).get("name") or (serialized or {}).get("id", ["chain"])[-1]
        self.runs[rid] = {
            "run_id": rid,
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "name": span_name,
            "run_type": "chain",
            "status": "running",
            "start_time": self._now(),
            "_t0": time.perf_counter(),
            "inputs_keys": list(inputs.keys()) if isinstance(inputs, dict) else [],
        }
        self.order.append(rid)

    def on_chain_end(self, outputs: Any, *, run_id: uuid.UUID, **kwargs: Any) -> None:
        rid = str(run_id)
        if rid in self.runs:
            span = self.runs[rid]
            span["status"] = "success"
            span["end_time"] = self._now()
            span["latency_ms"] = round((time.perf_counter() - span.pop("_t0")) * 1000, 2)
            if isinstance(outputs, dict):
                span["outputs_keys"] = list(outputs.keys())

    def on_chain_error(self, error: BaseException, *, run_id: uuid.UUID, **kwargs: Any) -> None:
        rid = str(run_id)
        if rid in self.runs:
            span = self.runs[rid]
            span["status"] = "error"
            span["end_time"] = self._now()
            span["latency_ms"] = round((time.perf_counter() - span.pop("_t0")) * 1000, 2)
            span["error"] = f"{type(error).__name__}: {error}"

    def to_dict(self, overall_status: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        spans = []
        for rid in self.order:
            s = dict(self.runs[rid])
            s.pop("_t0", None)
            spans.append(s)
        return {
            "trace_id": self.trace_id,
            "trace_name": self.trace_name,
            "status": overall_status,
            "span_count": len(spans),
            "spans": spans,
            **(extra or {}),
        }


def main() -> None:
    settings = get_settings()
    traces_dir = ROOT / "docs" / "traces"
    traces_dir.mkdir(parents=True, exist_ok=True)

    # 1. SUCCESSFUL TRACE: Hindi/English confirmation end-to-end
    store_ok = DataStore(settings, runtime_name="trace_success")
    store_ok.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    app_ok = build_voice_agent_graph(settings, store_ok)
    ok_tracer = LocalSpanTracer("shramii_successful_confirm_hi")

    ctx_ok = store_ok.get_visit_context("V004")
    ok_result = app_ok.invoke(
        {
            "run_id": ok_tracer.trace_id,
            "visit_id": ctx_ok["visit_id"],
            "customer_id": ctx_ok["customer_id"],
            "customer_name": ctx_ok["customer_name"],
            "visit_date": ctx_ok["visit_date"],
            "appliance": ctx_ok["appliance"],
            "booked_slot": ctx_ok["booked_slot"],
            "assigned_technician_id": ctx_ok["assigned_technician_id"],
            "customer_do_not_call": False,
            "dtmf_input": "1",
            "follow_up_text": "फ्रिज से बहुत आवाज़ आ रही है। शिव मंदिर के पास, 11 से 1 बजे ठीक है।",
            "transcript": [],
            "node_history": [],
        },
        config={"callbacks": [ok_tracer], "run_name": "shramii_successful_confirm_hi"},
    )
    ok_payload = ok_tracer.to_dict(
        "success",
        {
            "langsmith_project": settings.langchain_project,
            "langsmith_uploaded": settings.langchain_tracing_v2 and bool(settings.langchain_api_key),
            "scenario": "Hindi confirmation with structured extraction and DB commit",
            "final_decision": ok_result["decision"],
            "extracted_json": ok_result["extracted_details"],
        },
    )
    (traces_dir / "successful_trace.json").write_text(
        json.dumps(ok_payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    store_ok.close()

    # 2. FAILED TRACE: Simulated malformed LLM structured output in detail_agent
    store_fail = DataStore(settings, runtime_name="trace_failed")
    store_fail.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    app_fail = build_voice_agent_graph(settings, store_fail)
    fail_tracer = LocalSpanTracer("shramii_failed_detail_extraction")

    ctx_fail = store_fail.get_visit_context("V001")
    err_msg = None
    try:
        app_fail.invoke(
            {
                "run_id": fail_tracer.trace_id,
                "visit_id": ctx_fail["visit_id"],
                "customer_id": ctx_fail["customer_id"],
                "customer_name": ctx_fail["customer_name"],
                "visit_date": ctx_fail["visit_date"],
                "appliance": ctx_fail["appliance"],
                "booked_slot": ctx_fail["booked_slot"],
                "assigned_technician_id": ctx_fail["assigned_technician_id"],
                "customer_do_not_call": False,
                "dtmf_input": "1",
                "follow_up_text": "AC issue near MG Road Metro.",
                "simulate_failure": True,
                "transcript": [],
                "node_history": [],
            },
            config={"callbacks": [fail_tracer], "run_name": "shramii_failed_detail_extraction"},
        )
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"

    fail_payload = fail_tracer.to_dict(
        "error",
        {
            "langsmith_project": settings.langchain_project,
            "langsmith_uploaded": settings.langchain_tracing_v2 and bool(settings.langchain_api_key),
            "scenario": "Intentional failure inside detail_agent (malformed structured output)",
            "error": err_msg,
        },
    )
    (traces_dir / "failed_trace.json").write_text(
        json.dumps(fail_payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    store_fail.close()

    print(f"SUCCESS trace exported -> docs/traces/successful_trace.json ({ok_payload['span_count']} spans)")
    print(f"FAILED  trace exported -> docs/traces/failed_trace.json ({fail_payload['span_count']} spans | error={err_msg})")
    if settings.langchain_tracing_v2 and settings.langchain_api_key:
        from langchain_core.tracers.langchain import wait_for_all_tracers

        wait_for_all_tracers()
        endpoint = settings.langsmith_endpoint or "https://api.smith.langchain.com"
        print(f"Both traces ALSO sent to LangSmith project: {settings.langchain_project} (endpoint: {endpoint})")
    elif not settings.langchain_api_key:
        print("Note: LANGCHAIN_API_KEY not set — local JSON traces saved. Set LANGCHAIN_TRACING_V2=true and LANGCHAIN_API_KEY in .env to upload live URLs to LangSmith.")
    else:
        print("Note: LANGCHAIN_TRACING_V2 is false — local JSON traces saved. Set LANGCHAIN_TRACING_V2=true in .env to upload live URLs to LangSmith.")


if __name__ == "__main__":
    main()
