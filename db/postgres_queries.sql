-- =====================================================================
-- Shramii Voice AI Agent — PostgreSQL Demo Queries
-- =====================================================================

-- 1. REQUIRED DEMO QUERY: Tomorrow's final schedule grouped/ordered by technician
SELECT
    t.technician_id,
    t.name AS technician_name,
    fs.time_slot,
    fs.visit_id,
    c.name AS customer_name,
    c.phone,
    fs.appliance,
    fs.landmark,
    fs.source_type,
    fs.schedule_status,
    fs.decision_reason
FROM final_schedule fs
JOIN technicians t ON t.technician_id = fs.technician_id
JOIN customers c   ON c.customer_id   = fs.customer_id
WHERE fs.visit_date = '2026-12-29'
ORDER BY t.technician_id, fs.time_slot;

-- 2. Open (unbooked) technician slots for tomorrow
WITH all_slots AS (
    SELECT t.technician_id, t.name, s.time_slot
    FROM technicians t
    CROSS JOIN (VALUES
        ('09:00-11:00'),
        ('11:00-13:00'),
        ('14:00-16:00'),
        ('16:00-18:00')
    ) AS s(time_slot)
    WHERE t.active = TRUE
)
SELECT a.technician_id, a.name, a.time_slot
FROM all_slots a
LEFT JOIN final_schedule fs
  ON fs.technician_id = a.technician_id
 AND fs.time_slot     = a.time_slot
 AND fs.visit_date    = '2026-12-29'
WHERE fs.schedule_id IS NULL
ORDER BY a.time_slot, a.technician_id;

-- 3. All call responses saved (including wrong keys, no answer, contradictions, DND)
SELECT visit_id, customer_id, attempt_no, dtmf_input, response_type, raw_message, recorded_at
FROM call_responses
ORDER BY visit_id, response_id;

-- 4. Customers who opted out (Do-Not-Call compliance list)
SELECT customer_id, name, phone, dnd_updated_at
FROM customers
WHERE do_not_call = TRUE;

-- 5. Proof that double-booking is blocked (will raise UNIQUE constraint violation)
-- INSERT INTO final_schedule (visit_date, technician_id, time_slot, visit_id, customer_id, source_type, schedule_status, appliance, decision_reason)
-- VALUES ('2026-12-29', 'T1', '09:00-11:00', 'V999', 'C014', 'WAITLIST_BACKFILL', 'CONFIRMED', 'AC', 'Intentional duplicate test');
