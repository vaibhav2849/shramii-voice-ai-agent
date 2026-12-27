// =====================================================================
// Shramii Voice AI Agent — MongoDB Demo Document & Queries
// Stores flexible, nested, evolving records: full call transcripts,
// extracted bilingual JSON, RAG citations, and agent decision logs.
// =====================================================================

// Run against: mongosh mongodb://localhost:27017/shramii_repair db/mongo_queries.js

// 1. Example saved document (collection: call_logs)
const exampleCallLog = {
  run_id: "run-v003-20261229-001",
  visit_id: "V003",
  customer_id: "C003",
  visit_date: "2026-12-29",
  language: "en",
  transcript: [
    { role: "agent", text: "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule." },
    { role: "customer", dtmf: "1", text: "1" },
    { role: "agent", text: "Thanks for confirming! Please tell us the appliance problem, a nearby landmark, and your preferred time slot (Hindi or English)." },
    { role: "customer", text: "There is a burning smell coming from the geyser!" },
    { role: "agent", text: "SAFETY ALERT: Please turn off and unplug the geyser immediately if safe to do so. Do not use it. Connecting you to our emergency team right now." }
  ],
  extracted_json: {
    language: "en",
    intent: "EMERGENCY",
    appliance: "Geyser",
    problem_description: "Burning smell coming from the geyser",
    address_landmark: null,
    preferred_time_slot: null,
    raw_time_preference: null,
    is_time_ambiguous: false,
    urgency: "EMERGENCY",
    safety_hazard: true,
    customer_question: null,
    needs_human: true,
    confidence: 0.99
  },
  rag_result: null,
  decision_log: {
    action: "URGENT_HUMAN_HANDOFF",
    priority: "P0",
    human_handoff: true,
    assigned_technician_id: null,
    assigned_slot: null,
    reason: "Urgent safety hazard reported (burning smell); bypassed normal schedule and escalated immediately to human."
  },
  trace_id: "trace-v003-emergency",
  created_at: new Date().toISOString()
};

// 2. REQUIRED DEMO QUERY: Find all cases sent to a human (highest priority first)
db.call_logs.find(
  { "decision_log.human_handoff": true },
  {
    _id: 0,
    visit_id: 1,
    customer_id: 1,
    "extracted_json.intent": 1,
    "extracted_json.urgency": 1,
    "decision_log.action": 1,
    "decision_log.priority": 1,
    "decision_log.reason": 1,
    created_at: 1
  }
).sort({ "decision_log.priority": 1, created_at: 1 }).pretty();

// 3. Bonus query: Count cases by final agent action
db.call_logs.aggregate([
  { $group: { _id: "$decision_log.action", count: { $sum: 1 } } },
  { $sort: { count: -1 } }
]);
