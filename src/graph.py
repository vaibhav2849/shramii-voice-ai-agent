"""LangGraph StateGraph wiring the three agents, RAG lookup, and human handoff.

Flow:
  START -> calling_agent
             ├─(CONFIRM/RESCHEDULE)─> detail_agent
             │                          ├─(has question)─> rag_agent ─┐
             │                          └─(otherwise)─────────────────┼─> decision_agent
             └─(CANCEL/INVALID/NO_ANSWER/DND)─────────────────────────┘        │
                                                                 ├─(handoff)─> human_handoff ─┐
                                                                 └─(auto)─────────────────────┼─> save_audit -> END
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from db.store import DataStore
from src.agents.calling_agent import run_calling_agent
from src.agents.decision_agent import run_decision_agent
from src.agents.detail_agent import run_detail_agent
from src.config import Settings
from src.llm import build_extraction_chain
from src.rag import FAQRagService
from src.schemas import VoiceAgentState


def build_voice_agent_graph(settings: Settings, store: DataStore):
    """Compile and return the LangGraph workflow."""
    extraction_chain = build_extraction_chain(settings)
    rag_service = FAQRagService(settings.faq_path)

    def calling_node(state: VoiceAgentState) -> dict:
        return run_calling_agent(state, store)

    def detail_node(state: VoiceAgentState) -> dict:
        return run_detail_agent(state, extraction_chain, store)

    def rag_node(state: VoiceAgentState) -> dict:
        node_history = list(state.get("node_history", [])) + ["rag_agent"]
        transcript = list(state.get("transcript", []))
        details = state.get("extracted_details") or {}
        question = details.get("customer_question") or state.get("follow_up_text") or ""
        rag_ans = rag_service.answer_question(question)
        transcript.append({"role": "agent", "text": rag_ans.answer, "rag_source": rag_ans.source_section})
        return {
            "rag_result": rag_ans.model_dump(),
            "transcript": transcript,
            "node_history": node_history,
        }

    def decision_node(state: VoiceAgentState) -> dict:
        return run_decision_agent(state, store)

    def human_handoff_node(state: VoiceAgentState) -> dict:
        node_history = list(state.get("node_history", [])) + ["human_handoff"]
        transcript = list(state.get("transcript", []))
        decision = state.get("decision") or {}
        ticket_note = (
            f"[HUMAN HANDOFF TICKET] Priority={decision.get('priority')} | "
            f"Visit={state['visit_id']} | Reason={decision.get('reason')}"
        )
        transcript.append({"role": "system", "text": ticket_note})
        return {"transcript": transcript, "node_history": node_history}

    def save_audit_node(state: VoiceAgentState) -> dict:
        """Persist the full flexible call log document to MongoDB (or local JSON sim)."""
        node_history = list(state.get("node_history", [])) + ["save_audit"]
        doc = {
            "run_id": state["run_id"],
            "visit_id": state["visit_id"],
            "customer_id": state["customer_id"],
            "visit_date": state["visit_date"],
            "language": (state.get("extracted_details") or {}).get("language", "en"),
            "transcript": state.get("transcript", []),
            "extracted_json": state.get("extracted_details"),
            "rag_result": state.get("rag_result"),
            "decision_log": state.get("decision"),
            "node_history": node_history,
        }
        store.save_call_log(doc)
        return {"node_history": node_history}

    def route_after_calling(state: VoiceAgentState) -> str:
        return "detail_agent" if state.get("next_route") == "detail_agent" else "decision_agent"

    def route_after_detail(state: VoiceAgentState) -> str:
        return "rag_agent" if state.get("next_route") == "rag_agent" else "decision_agent"

    def route_after_decision(state: VoiceAgentState) -> str:
        decision = state.get("decision") or {}
        return "human_handoff" if decision.get("human_handoff") else "save_audit"

    graph = StateGraph(VoiceAgentState)
    graph.add_node("calling_agent", calling_node)
    graph.add_node("detail_agent", detail_node)
    graph.add_node("rag_agent", rag_node)
    graph.add_node("decision_agent", decision_node)
    graph.add_node("human_handoff", human_handoff_node)
    graph.add_node("save_audit", save_audit_node)

    graph.add_edge(START, "calling_agent")
    graph.add_conditional_edges(
        "calling_agent",
        route_after_calling,
        {"detail_agent": "detail_agent", "decision_agent": "decision_agent"},
    )
    graph.add_conditional_edges(
        "detail_agent",
        route_after_detail,
        {"rag_agent": "rag_agent", "decision_agent": "decision_agent"},
    )
    graph.add_edge("rag_agent", "decision_agent")
    graph.add_conditional_edges(
        "decision_agent",
        route_after_decision,
        {"human_handoff": "human_handoff", "save_audit": "save_audit"},
    )
    graph.add_edge("human_handoff", "save_audit")
    graph.add_edge("save_audit", END)

    return graph.compile()
