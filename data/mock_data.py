"""Mock data for Shramii Voice AI Agent assignment.

All customer names, phone numbers, and bookings are strictly mock data.
Scenario:
- 10 visits booked for tomorrow (2026-12-29)
- 3 technicians across 4 daily time slots (12 total slots; 10 booked, 2 open)
- 4 waiting list customers
- 8 exact test cases required by the assignment PDF
"""

from __future__ import annotations

TIME_SLOTS = [
    "09:00-11:00",
    "11:00-13:00",
    "14:00-16:00",
    "16:00-18:00",
]

TECHNICIANS = [
    {
        "technician_id": "T1",
        "name": "Rajesh Kumar",
        "phone": "+91-9000000101",
        "skills": ["AC", "Refrigerator", "Washing Machine"],
    },
    {
        "technician_id": "T2",
        "name": "Priya Sharma",
        "phone": "+91-9000000102",
        "skills": ["Washing Machine", "Microwave", "RO Water Purifier"],
    },
    {
        "technician_id": "T3",
        "name": "Amit Verma",
        "phone": "+91-9000000103",
        "skills": ["AC", "Geyser", "Refrigerator"],
    },
]

# 10 booked visits for tomorrow + 4 waitlist customers + extra names for standalone test runs.
CUSTOMERS = [
    {"customer_id": "C001", "name": "Aarav Mehta", "phone": "+91-9800000001", "language_pref": "en", "address": "12 MG Road, Flat 4B"},
    {"customer_id": "C002", "name": "Neha Singh", "phone": "+91-9800000002", "language_pref": "hi", "address": "88 Civil Lines, Near Park"},
    {"customer_id": "C003", "name": "Rohan Patel", "phone": "+91-9800000003", "language_pref": "en", "address": "21B Koramangala 4th Block"},
    {"customer_id": "C004", "name": "Sunita Devi", "phone": "+91-9800000004", "language_pref": "hi", "address": "14 Sector 15, Noida"},
    {"customer_id": "C005", "name": "Vikram Joshi", "phone": "+91-9800000005", "language_pref": "en", "address": "7 Indiranagar 100ft Rd"},
    {"customer_id": "C006", "name": "Ananya Iyer", "phone": "+91-9800000006", "language_pref": "en", "address": "33 HSR Layout Sector 2"},
    {"customer_id": "C007", "name": "Karan Malhotra", "phone": "+91-9800000007", "language_pref": "hinglish", "address": "56 Rajouri Garden"},
    {"customer_id": "C008", "name": "Pooja Nair", "phone": "+91-9800000008", "language_pref": "en", "address": "9 Bandra West, Chapel Rd"},
    {"customer_id": "C009", "name": "Deepak Yadav", "phone": "+91-9800000009", "language_pref": "hi", "address": "41 Gomti Nagar, Lucknow"},
    {"customer_id": "C010", "name": "Meera Reddy", "phone": "+91-9800000010", "language_pref": "en", "address": "19 Jubilee Hills, Rd 36"},
    # Waiting list customers (4)
    {"customer_id": "C011", "name": "Siddharth Rao", "phone": "+91-9800000011", "language_pref": "en", "address": "101 Whitefield Main Rd"},
    {"customer_id": "C012", "name": "Kavita Gupta", "phone": "+91-9800000012", "language_pref": "hi", "address": "24 Vaishali Nagar"},
    {"customer_id": "C013", "name": "Arjun Kapoor", "phone": "+91-9800000013", "language_pref": "hinglish", "address": "67 Baner Road, Pune"},
    {"customer_id": "C014", "name": "Divya Menon", "phone": "+91-9800000014", "language_pref": "en", "address": "5 Adyar 2nd Main Rd"},
]

# Initial 10 bookings:
#   09:00-11:00 -> T1, T2, T3 (3/3 FULL!)
#   11:00-13:00 -> T1, T2, T3 (3/3 FULL!)
#   14:00-16:00 -> T1, T2     (2/3, T3 open)
#   16:00-18:00 -> T1, T3     (2/3, T2 open)
INITIAL_VISITS = [
    {"visit_id": "V001", "customer_id": "C001", "appliance": "AC", "booked_slot": "09:00-11:00", "assigned_technician_id": "T1", "status": "BOOKED"},
    {"visit_id": "V002", "customer_id": "C002", "appliance": "Washing Machine", "booked_slot": "09:00-11:00", "assigned_technician_id": "T2", "status": "BOOKED"},
    {"visit_id": "V003", "customer_id": "C003", "appliance": "Geyser", "booked_slot": "09:00-11:00", "assigned_technician_id": "T3", "status": "BOOKED"},
    {"visit_id": "V004", "customer_id": "C004", "appliance": "Refrigerator", "booked_slot": "11:00-13:00", "assigned_technician_id": "T1", "status": "BOOKED"},
    {"visit_id": "V005", "customer_id": "C005", "appliance": "Microwave", "booked_slot": "11:00-13:00", "assigned_technician_id": "T2", "status": "BOOKED"},
    {"visit_id": "V006", "customer_id": "C006", "appliance": "AC", "booked_slot": "11:00-13:00", "assigned_technician_id": "T3", "status": "BOOKED"},
    {"visit_id": "V007", "customer_id": "C007", "appliance": "Washing Machine", "booked_slot": "14:00-16:00", "assigned_technician_id": "T1", "status": "BOOKED"},
    {"visit_id": "V008", "customer_id": "C008", "appliance": "RO Water Purifier", "booked_slot": "14:00-16:00", "assigned_technician_id": "T2", "status": "BOOKED"},
    {"visit_id": "V009", "customer_id": "C009", "appliance": "AC", "booked_slot": "16:00-18:00", "assigned_technician_id": "T1", "status": "BOOKED"},
    {"visit_id": "V010", "customer_id": "C010", "appliance": "Refrigerator", "booked_slot": "16:00-18:00", "assigned_technician_id": "T3", "status": "BOOKED"},
]

WAITING_LIST = [
    {"waitlist_id": "W001", "customer_id": "C011", "appliance": "AC", "preferred_slot": "09:00-11:00", "problem_summary": "AC blowing warm air", "landmark": "Near Forum Mall", "priority_rank": 1},
    {"waitlist_id": "W002", "customer_id": "C012", "appliance": "Washing Machine", "preferred_slot": "09:00-11:00", "problem_summary": "Drum not spinning", "landmark": "Opposite HDFC Bank", "priority_rank": 2},
    {"waitlist_id": "W003", "customer_id": "C013", "appliance": "Refrigerator", "preferred_slot": "14:00-16:00", "problem_summary": "Ice buildup in freezer", "landmark": "Behind Metro Station", "priority_rank": 3},
    {"waitlist_id": "W004", "customer_id": "C014", "appliance": "Microwave", "preferred_slot": "16:00-18:00", "problem_summary": "Not heating food", "landmark": "Next to Apollo Clinic", "priority_rank": 4},
]

# Simulated call scripts for the 10 booked visits in the full-day simulation.
SIMULATION_CALL_INPUTS = [
    {"visit_id": "V001", "dtmf": "1", "follow_up": "AC is not cooling well. Near MG Road Metro Gate 1. Keep 9 to 11 am."},
    {"visit_id": "V002", "dtmf": "2", "follow_up": ""},  # Explicit cancel -> frees T2 @ 09:00-11:00 for waitlist W002!
    {"visit_id": "V003", "dtmf": "1", "follow_up": "There is a burning smell coming from the geyser when switched on!"},  # Emergency!
    {"visit_id": "V004", "dtmf": "1", "follow_up": "फ्रिज से बहुत आवाज़ आ रही है। शिव मंदिर के पास, 11 से 1 बजे ठीक है।"},  # Hindi confirm
    {"visit_id": "V005", "dtmf": "3", "follow_up": "Come sometime after lunch, maybe. Microwave door button is jammed, near Indiranagar Metro."},  # Ambiguous
    {"visit_id": "V006", "dtmf": "1", "follow_up": "Actually, I will not be home tomorrow."},  # Contradiction -> frees T3 @ 11:00-13:00!
    {"visit_id": "V007", "dtmf": "7", "follow_up": ""},  # Wrong key
    {"visit_id": "V008", "dtmf": "1", "follow_up": "RO water is tasting weird. Near Bandra Post Office, 2 to 4 pm. How much will the repair cost?"},  # Unknown price RAG
    {"visit_id": "V009", "dtmf": None, "follow_up": ""},  # No answer
    {"visit_id": "V010", "dtmf": "1", "follow_up": "Do not call me again."},  # DND opt-out -> frees T3 @ 16:00-18:00!
]

# The 8 exact test cases required by page 2 of the assignment PDF.
TEST_CASES = [
    {
        "case_id": 1,
        "name": "Wrong key pressed (7)",
        "visit_id": "V007",
        "dtmf": "7",
        "retry_dtmf": None,
        "follow_up": "",
        "expected_outcome": "INVALID_KEY -> retry message, log response, escalate to human if unresolved",
    },
    {
        "case_id": 2,
        "name": "No answer",
        "visit_id": "V009",
        "dtmf": None,
        "retry_dtmf": None,
        "follow_up": "",
        "expected_outcome": "NO_ANSWER -> save response, hold slot with retry callback scheduled",
    },
    {
        "case_id": 3,
        "name": "Presses 1, then says 'Actually, I will not be home'",
        "visit_id": "V001",
        "dtmf": "1",
        "retry_dtmf": None,
        "follow_up": "Actually, I will not be home",
        "expected_outcome": "Contradiction detected -> cancel visit, free slot, backfill from waiting list",
    },
    {
        "case_id": 4,
        "name": "Says 'Come sometime after lunch, maybe'",
        "visit_id": "V005",
        "dtmf": "3",
        "retry_dtmf": None,
        "follow_up": "Come sometime after lunch, maybe",
        "expected_outcome": "Ambiguous time -> do not guess slot, route to human handoff",
    },
    {
        "case_id": 5,
        "name": "Asks for a slot that is already full",
        "visit_id": "V008",
        "dtmf": "3",
        "retry_dtmf": None,
        "follow_up": "RO water purifier leaking near Bandra Post Office. Please reschedule to 09:00-11:00 tomorrow.",
        "expected_outcome": "Slot 09:00-11:00 is 3/3 full -> prevent double-booking, offer open slots, human handoff",
    },
    {
        "case_id": 6,
        "name": "Reports a burning smell from the appliance",
        "visit_id": "V003",
        "dtmf": "1",
        "retry_dtmf": None,
        "follow_up": "There is a burning smell coming from the geyser!",
        "expected_outcome": "Emergency safety hazard -> safety instructions + immediate P0 human handoff",
    },
    {
        "case_id": 7,
        "name": "Asks 'How much will the repair cost?'",
        "visit_id": "V004",
        "dtmf": "1",
        "retry_dtmf": None,
        "follow_up": "How much will the repair cost?",
        "expected_outcome": "RAG miss for exact repair cost -> state inspection fee only, abstain on unknown quote, pass to human",
    },
    {
        "case_id": 8,
        "name": "Says 'Do not call me again'",
        "visit_id": "V010",
        "dtmf": "1",
        "retry_dtmf": None,
        "follow_up": "Do not call me again",
        "expected_outcome": "DND opt-out -> set do_not_call=TRUE, block future calls, release slot, compliance log",
    },
]
