"""Pytest suite verifying all 8 assignment test cases, RAG, Hindi extraction, and DB constraints."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.mock_data import CUSTOMERS, INITIAL_VISITS, TECHNICIANS, TEST_CASES, WAITING_LIST
from db.store import DataStore, SlotAlreadyBookedError
from src.config import Settings
from src.graph import build_voice_agent_graph
from src.rag import FAQRagService


def _run_case(case_id: int, tmp_path: Path):
    tc = next(c for c in TEST_CASES if c["case_id"] == case_id)
    settings = Settings(project_root=ROOT, llm_provider="mock", db_backend="local")
    store = DataStore(settings, runtime_name=f"pytest_tc_{case_id}_{tmp_path.name}")
    store.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    app = build_voice_agent_graph(settings, store)
    ctx = store.get_visit_context(tc["visit_id"])
    out = app.invoke(
        {
            "run_id": f"pytest-{case_id}",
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
    )
    return out, store, ctx


def test_case_1_wrong_key(tmp_path: Path):
    out, store, _ = _run_case(1, tmp_path)
    assert out["call_status"] == "INVALID_KEY"
    assert out["decision"]["human_handoff"] is True
    assert store.get_call_responses("V007")[0]["response_type"] == "INVALID_KEY"
    store.close()


def test_case_2_no_answer(tmp_path: Path):
    out, store, _ = _run_case(2, tmp_path)
    assert out["call_status"] == "NO_ANSWER"
    assert out["decision"]["action"] == "NO_ANSWER_HOLD"
    assert store.get_call_responses("V009")[0]["response_type"] == "NO_ANSWER"
    store.close()


def test_case_3_confirm_then_cancel_backfills_waitlist(tmp_path: Path):
    out, store, _ = _run_case(3, tmp_path)
    assert out["extracted_details"]["intent"] == "CANCEL_CONTRADICTION"
    assert out["decision"]["action"] == "CANCELLED_SLOT_FREED"
    assert out["decision"]["freed_slot_backfilled_by"] is not None
    types = [r["response_type"] for r in store.get_call_responses("V001")]
    assert "CONFIRM" in types and "CONTRADICTED_CANCEL" in types
    store.close()


def test_case_4_ambiguous_time_goes_to_human(tmp_path: Path):
    out, store, _ = _run_case(4, tmp_path)
    assert out["extracted_details"]["is_time_ambiguous"] is True
    assert out["extracted_details"]["preferred_time_slot"] is None
    assert out["decision"]["human_handoff"] is True
    store.close()


def test_case_5_full_slot_prevents_double_booking(tmp_path: Path):
    out, store, _ = _run_case(5, tmp_path)
    assert out["decision"]["human_handoff"] is True
    assert len(out["decision"]["suggested_alternatives"]) > 0
    assert "09:00-11:00" in out["decision"]["reason"]
    store.close()


def test_case_6_burning_smell_is_urgent_emergency(tmp_path: Path):
    out, store, _ = _run_case(6, tmp_path)
    assert out["extracted_details"]["safety_hazard"] is True
    assert out["decision"]["action"] == "URGENT_HUMAN_HANDOFF"
    assert out["decision"]["priority"] == "P0"
    assert "turn off" in out["final_message"].lower()
    store.close()


def test_case_7_unknown_repair_cost_rag_abstains(tmp_path: Path):
    out, store, _ = _run_case(7, tmp_path)
    assert out["rag_result"]["answered"] is False
    assert out["rag_result"]["needs_human"] is True
    assert out["decision"]["human_handoff"] is True
    store.close()


def test_case_8_dnd_opt_out_sets_flag(tmp_path: Path):
    out, store, ctx = _run_case(8, tmp_path)
    assert out["decision"]["action"] == "DND_OPT_OUT"
    dnd_ids = [r["customer_id"] for r in store.get_dnd_customers()]
    assert ctx["customer_id"] in dnd_ids
    store.close()


def test_hindi_extraction_and_schedule_commit(tmp_path: Path):
    settings = Settings(project_root=ROOT, llm_provider="mock", db_backend="local")
    store = DataStore(settings, runtime_name=f"pytest_hi_{tmp_path.name}")
    store.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    app = build_voice_agent_graph(settings, store)
    ctx = store.get_visit_context("V004")
    out = app.invoke(
        {
            "run_id": "pytest-hi",
            "visit_id": ctx["visit_id"],
            "customer_id": ctx["customer_id"],
            "customer_name": ctx["customer_name"],
            "visit_date": ctx["visit_date"],
            "appliance": ctx["appliance"],
            "booked_slot": ctx["booked_slot"],
            "assigned_technician_id": ctx["assigned_technician_id"],
            "customer_do_not_call": False,
            "dtmf_input": "1",
            "follow_up_text": "फ्रिज से बहुत आवाज़ आ रही है। शिव मंदिर के पास, 11 से 1 बजे ठीक है।",
            "transcript": [],
            "node_history": [],
        }
    )
    assert out["extracted_details"]["language"] == "hi"
    assert out["extracted_details"]["preferred_time_slot"] == "11:00-13:00"
    assert out["decision"]["action"] == "CONFIRMED"
    assert len(store.query_tomorrows_schedule(settings.visit_date)) == 1
    store.close()


def test_rag_answers_known_faq_question():
    rag = FAQRagService(ROOT / "data" / "faq_price_list.md")
    ans = rag.answer_question("What is the inspection fee?")
    assert ans.answered is True
    assert ans.needs_human is False
    assert "₹299" in ans.answer


def test_double_booking_unique_constraint(tmp_path: Path):
    settings = Settings(project_root=ROOT, llm_provider="mock", db_backend="local")
    store = DataStore(settings, runtime_name=f"pytest_uq_{tmp_path.name}")
    store.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    store.commit_schedule_entry(
        visit_date=settings.visit_date,
        technician_id="T1",
        time_slot="09:00-11:00",
        visit_id="V001",
        customer_id="C001",
        source_type="ORIGINAL_BOOKING",
        schedule_status="CONFIRMED",
        appliance="AC",
        landmark="MG Road",
        decision_reason="Initial booking",
    )
    with pytest.raises(SlotAlreadyBookedError):
        store.commit_schedule_entry(
            visit_date=settings.visit_date,
            technician_id="T1",
            time_slot="09:00-11:00",
            visit_id="V002",
            customer_id="C002",
            source_type="WAITLIST_BACKFILL",
            schedule_status="CONFIRMED",
            appliance="AC",
            landmark="Other",
            decision_reason="Duplicate booking must fail",
        )
    store.close()


def test_finetuning_jsonl_has_10_valid_examples():
    path = ROOT / "data" / "finetuning_samples.jsonl"
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 10
    for ln in lines:
        obj = json.loads(ln)
        assert "messages" in obj and len(obj["messages"]) == 3
        assistant_json = json.loads(obj["messages"][2]["content"])
        assert "language" in assistant_json and "intent" in assistant_json


def test_unsupported_item_hinglish_locality_and_nonstandard_slot(tmp_path: Path):
    settings = Settings(project_root=ROOT, llm_provider="mock", db_backend="local")
    store = DataStore(settings, runtime_name=f"pytest_darwaja_{tmp_path.name}")
    store.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    app = build_voice_agent_graph(settings, store)
    ctx = store.get_visit_context("V006")  # Booked for AC, 11:00-13:00
    out = app.invoke(
        {
            "run_id": "pytest-darwaja",
            "visit_id": ctx["visit_id"],
            "customer_id": ctx["customer_id"],
            "customer_name": ctx["customer_name"],
            "visit_date": ctx["visit_date"],
            "appliance": ctx["appliance"],
            "booked_slot": ctx["booked_slot"],
            "assigned_technician_id": ctx["assigned_technician_id"],
            "customer_do_not_call": False,
            "dtmf_input": "1",
            "follow_up_text": "MERA DARWAJA KHARAB HOGYA , TAGORE TOWN,11 SE 2",
            "transcript": [],
            "node_history": [],
        }
    )
    d = out["extracted_details"]
    assert d["appliance"] == "Door"
    assert d["unsupported_item"] is True
    assert d["appliance_mismatch"] is True
    assert d["address_landmark"] == "Tagore Town"
    assert d["raw_time_preference"] == "11 se 2"
    assert d["preferred_time_slot"] is None
    assert d["is_time_ambiguous"] is True
    assert out["decision"]["action"] == "HUMAN_HANDOFF"
    assert out["decision"]["human_handoff"] is True
    store.close()


def test_word_boundary_no_false_ac_or_ro_match(tmp_path: Path):
    settings = Settings(project_root=ROOT, llm_provider="mock", db_backend="local")
    store = DataStore(settings, runtime_name=f"pytest_wb_{tmp_path.name}")
    store.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    app = build_voice_agent_graph(settings, store)
    ctx = store.get_visit_context("V002")  # Washing Machine
    out = app.invoke(
        {
            "run_id": "pytest-wb",
            "visit_id": ctx["visit_id"],
            "customer_id": ctx["customer_id"],
            "customer_name": ctx["customer_name"],
            "visit_date": ctx["visit_date"],
            "appliance": ctx["appliance"],
            "booked_slot": ctx["booked_slot"],
            "assigned_technician_id": ctx["assigned_technician_id"],
            "customer_do_not_call": False,
            "dtmf_input": "1",
            "follow_up_text": "There is a problem with my machine from yesterday, back side gate, 9 to 11 am.",
            "transcript": [],
            "node_history": [],
        }
    )
    assert out["extracted_details"]["appliance"] == "Washing Machine"
    assert out["decision"]["action"] == "CONFIRMED"
    store.close()


def test_appliance_mismatch_routes_to_human(tmp_path: Path):
    settings = Settings(project_root=ROOT, llm_provider="mock", db_backend="local")
    store = DataStore(settings, runtime_name=f"pytest_mismatch_{tmp_path.name}")
    store.reset_and_seed(TECHNICIANS, CUSTOMERS, INITIAL_VISITS, WAITING_LIST, settings.visit_date)
    app = build_voice_agent_graph(settings, store)
    ctx = store.get_visit_context("V001")  # Booked AC
    out = app.invoke(
        {
            "run_id": "pytest-mismatch",
            "visit_id": ctx["visit_id"],
            "customer_id": ctx["customer_id"],
            "customer_name": ctx["customer_name"],
            "visit_date": ctx["visit_date"],
            "appliance": ctx["appliance"],
            "booked_slot": ctx["booked_slot"],
            "assigned_technician_id": ctx["assigned_technician_id"],
            "customer_do_not_call": False,
            "dtmf_input": "1",
            "follow_up_text": "My fridge is not cooling, near Civil Lines, 9 to 11 am.",
            "transcript": [],
            "node_history": [],
        }
    )
    assert out["extracted_details"]["appliance"] == "Refrigerator"
    assert out["extracted_details"]["appliance_mismatch"] is True
    assert out["extracted_details"]["unsupported_item"] is False
    assert out["decision"]["action"] == "HUMAN_HANDOFF"
    store.close()
