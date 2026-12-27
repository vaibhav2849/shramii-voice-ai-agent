-- =====================================================================
-- Shramii Voice AI Agent — PostgreSQL Schema
-- Stores structured, transactional, relational records that need ACID
-- guarantees and strict constraints (especially preventing double-booking).
-- =====================================================================

CREATE TABLE IF NOT EXISTS customers (
    customer_id      VARCHAR(16) PRIMARY KEY,
    name             VARCHAR(100) NOT NULL,
    phone            VARCHAR(20) NOT NULL UNIQUE,
    language_pref    VARCHAR(16) NOT NULL DEFAULT 'en'
                     CHECK (language_pref IN ('en', 'hi', 'hinglish')),
    address          TEXT NOT NULL,
    do_not_call      BOOLEAN NOT NULL DEFAULT FALSE,
    dnd_updated_at   TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS technicians (
    technician_id    VARCHAR(16) PRIMARY KEY,
    name             VARCHAR(100) NOT NULL,
    phone            VARCHAR(20) NOT NULL UNIQUE,
    skills           TEXT[] NOT NULL,
    active           BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS visits (
    visit_id                VARCHAR(16) PRIMARY KEY,
    customer_id             VARCHAR(16) NOT NULL REFERENCES customers(customer_id),
    visit_date              DATE NOT NULL,
    appliance               VARCHAR(60) NOT NULL,
    booked_slot             VARCHAR(20) NOT NULL
                            CHECK (booked_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    assigned_technician_id  VARCHAR(16) NOT NULL REFERENCES technicians(technician_id),
    status                  VARCHAR(32) NOT NULL DEFAULT 'BOOKED'
                            CHECK (status IN (
                                'BOOKED',
                                'CONFIRMED',
                                'RESCHEDULED',
                                'CANCELLED',
                                'NO_ANSWER_HOLD',
                                'HUMAN_HANDOFF',
                                'URGENT_HANDOFF',
                                'DND_CANCELLED'
                            )),
    retry_count             INT NOT NULL DEFAULT 0,
    landmark                TEXT,
    problem_summary         TEXT,
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS waiting_list (
    waitlist_id      VARCHAR(16) PRIMARY KEY,
    customer_id      VARCHAR(16) NOT NULL REFERENCES customers(customer_id),
    visit_date       DATE NOT NULL,
    appliance        VARCHAR(60) NOT NULL,
    preferred_slot   VARCHAR(20) NOT NULL
                     CHECK (preferred_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    problem_summary  TEXT,
    landmark         TEXT,
    priority_rank    INT NOT NULL,
    status           VARCHAR(24) NOT NULL DEFAULT 'WAITING'
                     CHECK (status IN ('WAITING', 'ASSIGNED', 'EXPIRED')),
    assigned_visit_id VARCHAR(16),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS call_responses (
    response_id      BIGSERIAL PRIMARY KEY,
    visit_id         VARCHAR(16) NOT NULL REFERENCES visits(visit_id),
    customer_id      VARCHAR(16) NOT NULL REFERENCES customers(customer_id),
    attempt_no       INT NOT NULL DEFAULT 1,
    dtmf_input       VARCHAR(16),
    response_type    VARCHAR(32) NOT NULL
                     CHECK (response_type IN (
                         'CONFIRM',
                         'CANCEL',
                         'RESCHEDULE',
                         'INVALID_KEY',
                         'NO_ANSWER',
                         'CONTRADICTED_CANCEL',
                         'DND_OPT_OUT',
                         'FOLLOW_UP_TEXT'
                     )),
    raw_message      TEXT,
    agent_reply      TEXT NOT NULL,
    recorded_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- =====================================================================
-- CRITICAL DOUBLE-BOOKING GUARD:
-- UNIQUE (technician_id, visit_date, time_slot) makes it IMPOSSIBLE at
-- the database level to assign two customers to the same technician in
-- the same slot — even under concurrent webhook/worker requests.
-- =====================================================================
CREATE TABLE IF NOT EXISTS final_schedule (
    schedule_id      BIGSERIAL PRIMARY KEY,
    visit_date       DATE NOT NULL,
    technician_id    VARCHAR(16) NOT NULL REFERENCES technicians(technician_id),
    time_slot        VARCHAR(20) NOT NULL
                     CHECK (time_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    visit_id         VARCHAR(16) NOT NULL UNIQUE REFERENCES visits(visit_id),
    customer_id      VARCHAR(16) NOT NULL REFERENCES customers(customer_id),
    source_type      VARCHAR(24) NOT NULL
                     CHECK (source_type IN ('ORIGINAL_BOOKING', 'WAITLIST_BACKFILL')),
    schedule_status  VARCHAR(24) NOT NULL
                     CHECK (schedule_status IN ('CONFIRMED', 'RESCHEDULED', 'HOLD_RETRY')),
    appliance        VARCHAR(60) NOT NULL,
    landmark         TEXT,
    decision_reason  TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_technician_date_slot UNIQUE (technician_id, visit_date, time_slot)
);

CREATE INDEX IF NOT EXISTS idx_visits_date_status ON visits(visit_date, status);
CREATE INDEX IF NOT EXISTS idx_waitlist_date_priority ON waiting_list(visit_date, status, priority_rank);
CREATE INDEX IF NOT EXISTS idx_call_responses_visit ON call_responses(visit_id, recorded_at);
