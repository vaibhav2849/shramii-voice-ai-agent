"""Unified database layer for PostgreSQL + MongoDB (with local SQLite/JSON fallback).

Why two databases?
- PostgreSQL (structured / relational / transactional):
  customers, technicians, visits, waiting_list, call_responses, final_schedule.
  Enforces foreign keys and UNIQUE (technician_id, visit_date, time_slot) so
  a technician can NEVER be double-booked.
- MongoDB (flexible / nested / append-only logs):
  call transcripts, extracted bilingual JSON, RAG results, agent decision logs.
  Schema can evolve as new fields/languages/models are added.

Set DB_BACKEND=real in .env (with `docker compose up -d`) to use live
PostgreSQL + MongoDB. Default DB_BACKEND=local uses SQLite (enforcing the
exact same UNIQUE slot constraint) and a JSON file simulating MongoDB.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import Settings

SQLITE_SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
    customer_id      TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    phone            TEXT NOT NULL UNIQUE,
    language_pref    TEXT NOT NULL DEFAULT 'en' CHECK (language_pref IN ('en', 'hi', 'hinglish')),
    address          TEXT NOT NULL,
    do_not_call      INTEGER NOT NULL DEFAULT 0,
    dnd_updated_at   TEXT,
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS technicians (
    technician_id    TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    phone            TEXT NOT NULL UNIQUE,
    skills           TEXT NOT NULL, -- JSON array
    active           INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS visits (
    visit_id                TEXT PRIMARY KEY,
    customer_id             TEXT NOT NULL REFERENCES customers(customer_id),
    visit_date              TEXT NOT NULL,
    appliance               TEXT NOT NULL,
    booked_slot             TEXT NOT NULL CHECK (booked_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    assigned_technician_id  TEXT NOT NULL REFERENCES technicians(technician_id),
    status                  TEXT NOT NULL DEFAULT 'BOOKED',
    retry_count             INTEGER NOT NULL DEFAULT 0,
    landmark                TEXT,
    problem_summary         TEXT,
    updated_at              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS waiting_list (
    waitlist_id       TEXT PRIMARY KEY,
    customer_id       TEXT NOT NULL REFERENCES customers(customer_id),
    visit_date        TEXT NOT NULL,
    appliance         TEXT NOT NULL,
    preferred_slot    TEXT NOT NULL CHECK (preferred_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    problem_summary   TEXT,
    landmark          TEXT,
    priority_rank     INTEGER NOT NULL,
    status            TEXT NOT NULL DEFAULT 'WAITING' CHECK (status IN ('WAITING', 'ASSIGNED', 'EXPIRED')),
    assigned_visit_id TEXT,
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS call_responses (
    response_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_id       TEXT NOT NULL REFERENCES visits(visit_id),
    customer_id    TEXT NOT NULL REFERENCES customers(customer_id),
    attempt_no     INTEGER NOT NULL DEFAULT 1,
    dtmf_input     TEXT,
    response_type  TEXT NOT NULL,
    raw_message    TEXT,
    agent_reply    TEXT NOT NULL,
    recorded_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS final_schedule (
    schedule_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_date      TEXT NOT NULL,
    technician_id   TEXT NOT NULL REFERENCES technicians(technician_id),
    time_slot       TEXT NOT NULL CHECK (time_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    visit_id        TEXT NOT NULL UNIQUE REFERENCES visits(visit_id),
    customer_id     TEXT NOT NULL REFERENCES customers(customer_id),
    source_type     TEXT NOT NULL CHECK (source_type IN ('ORIGINAL_BOOKING', 'WAITLIST_BACKFILL')),
    schedule_status TEXT NOT NULL CHECK (schedule_status IN ('CONFIRMED', 'RESCHEDULED', 'HOLD_RETRY')),
    appliance       TEXT NOT NULL,
    landmark        TEXT,
    decision_reason TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    CONSTRAINT uq_technician_date_slot UNIQUE (technician_id, visit_date, time_slot)
);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SlotAlreadyBookedError(Exception):
    """Raised when attempting to double-book the same (technician, date, slot)."""


class DataStore:
    """Clean repository wrapping both relational (Postgres/SQLite) and document (Mongo/JSON) stores."""

    def __init__(self, settings: Settings, runtime_name: str = "default") -> None:
        self.settings = settings
        self.backend = settings.db_backend
        self.runtime_name = runtime_name

        if self.backend == "real":
            import psycopg
            from psycopg.rows import dict_row
            from pymongo import MongoClient

            self._pg_conn = psycopg.connect(settings.postgres_url, row_factory=dict_row, autocommit=True)
            self._mongo_client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=3000)
            self._mongo_col = self._mongo_client[settings.mongo_db_name]["call_logs"]
            self._init_real_schema()
            self._sqlite = None
            self._mongo_file = None
        else:
            runtime_dir = settings.project_root / "data" / "runtime"
            runtime_dir.mkdir(parents=True, exist_ok=True)
            self._sqlite_path = runtime_dir / f"{runtime_name}_postgres_sim.db"
            self._mongo_file = runtime_dir / f"{runtime_name}_mongo_call_logs.json"
            self._sqlite = sqlite3.connect(self._sqlite_path)
            self._sqlite.row_factory = sqlite3.Row
            self._sqlite.executescript(SQLITE_SCHEMA)
            if not self._mongo_file.exists():
                self._mongo_file.write_text("[]", encoding="utf-8")
            self._pg_conn = None
            self._mongo_col = None

    def _init_real_schema(self) -> None:
        schema_sql = (self.settings.project_root / "db" / "postgres_schema.sql").read_text(encoding="utf-8")
        with self._pg_conn.cursor() as cur:
            cur.execute(schema_sql)

    def close(self) -> None:
        if self._sqlite is not None:
            self._sqlite.close()
        if self._pg_conn is not None:
            self._pg_conn.close()
        if self.backend == "real":
            self._mongo_client.close()

    def reset_and_seed(
        self,
        technicians: list[dict[str, Any]],
        customers: list[dict[str, Any]],
        visits: list[dict[str, Any]],
        waiting_list: list[dict[str, Any]],
        visit_date: str,
    ) -> None:
        """Reset all tables/collections and load fresh mock data for repeatable runs."""
        now = _now_iso()
        if self.backend == "real":
            with self._pg_conn.cursor() as cur:
                cur.execute(
                    "TRUNCATE TABLE final_schedule, call_responses, waiting_list, visits, technicians, customers RESTART IDENTITY CASCADE"
                )
                for t in technicians:
                    cur.execute(
                        "INSERT INTO technicians (technician_id, name, phone, skills) VALUES (%s, %s, %s, %s)",
                        (t["technician_id"], t["name"], t["phone"], t["skills"]),
                    )
                for c in customers:
                    cur.execute(
                        "INSERT INTO customers (customer_id, name, phone, language_pref, address) VALUES (%s, %s, %s, %s, %s)",
                        (c["customer_id"], c["name"], c["phone"], c["language_pref"], c["address"]),
                    )
                for v in visits:
                    cur.execute(
                        """INSERT INTO visits (visit_id, customer_id, visit_date, appliance, booked_slot, assigned_technician_id, status)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                        (v["visit_id"], v["customer_id"], visit_date, v["appliance"], v["booked_slot"], v["assigned_technician_id"], v["status"]),
                    )
                for w in waiting_list:
                    cur.execute(
                        """INSERT INTO waiting_list (waitlist_id, customer_id, visit_date, appliance, preferred_slot, problem_summary, landmark, priority_rank)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                        (w["waitlist_id"], w["customer_id"], visit_date, w["appliance"], w["preferred_slot"], w["problem_summary"], w["landmark"], w["priority_rank"]),
                    )
            self._mongo_col.delete_many({})
            return

        cur = self._sqlite.cursor()
        for tbl in ("final_schedule", "call_responses", "waiting_list", "visits", "technicians", "customers"):
            cur.execute(f"DELETE FROM {tbl}")
        for t in technicians:
            cur.execute(
                "INSERT INTO technicians (technician_id, name, phone, skills) VALUES (?, ?, ?, ?)",
                (t["technician_id"], t["name"], t["phone"], json.dumps(t["skills"])),
            )
        for c in customers:
            cur.execute(
                "INSERT INTO customers (customer_id, name, phone, language_pref, address, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (c["customer_id"], c["name"], c["phone"], c["language_pref"], c["address"], now),
            )
        for v in visits:
            cur.execute(
                """INSERT INTO visits (visit_id, customer_id, visit_date, appliance, booked_slot, assigned_technician_id, status, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (v["visit_id"], v["customer_id"], visit_date, v["appliance"], v["booked_slot"], v["assigned_technician_id"], v["status"], now),
            )
        for w in waiting_list:
            cur.execute(
                """INSERT INTO waiting_list (waitlist_id, customer_id, visit_date, appliance, preferred_slot, problem_summary, landmark, priority_rank, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (w["waitlist_id"], w["customer_id"], visit_date, w["appliance"], w["preferred_slot"], w["problem_summary"], w["landmark"], w["priority_rank"], now),
            )
        self._sqlite.commit()
        self._mongo_file.write_text("[]", encoding="utf-8")

    def _fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        if self.backend == "real":
            with self._pg_conn.cursor() as cur:
                cur.execute(sql.replace("?", "%s"), params)
                return [dict(r) for r in cur.fetchall()]
        rows = self._sqlite.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def _fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        rows = self._fetchall(sql, params)
        return rows[0] if rows else None

    def _execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        if self.backend == "real":
            with self._pg_conn.cursor() as cur:
                cur.execute(sql.replace("?", "%s"), params)
            return
        self._sqlite.execute(sql, params)
        self._sqlite.commit()

    def get_visit_context(self, visit_id: str) -> dict[str, Any]:
        row = self._fetchone(
            """SELECT v.visit_id, v.customer_id, v.visit_date, v.appliance, v.booked_slot,
                      v.assigned_technician_id, v.status, v.retry_count,
                      c.name AS customer_name, c.phone AS customer_phone,
                      c.language_pref, c.address, c.do_not_call,
                      t.name AS technician_name
               FROM visits v
               JOIN customers c ON c.customer_id = v.customer_id
               JOIN technicians t ON t.technician_id = v.assigned_technician_id
               WHERE v.visit_id = ?""",
            (visit_id,),
        )
        if not row:
            raise ValueError(f"Visit not found: {visit_id}")
        row["visit_date"] = str(row["visit_date"])
        row["do_not_call"] = bool(row["do_not_call"])
        return row

    def record_call_response(
        self,
        visit_id: str,
        customer_id: str,
        attempt_no: int,
        dtmf_input: str | None,
        response_type: str,
        raw_message: str | None,
        agent_reply: str,
    ) -> None:
        if self.backend == "real":
            self._execute(
                """INSERT INTO call_responses (visit_id, customer_id, attempt_no, dtmf_input, response_type, raw_message, agent_reply)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (visit_id, customer_id, attempt_no, dtmf_input, response_type, raw_message, agent_reply),
            )
        else:
            self._execute(
                """INSERT INTO call_responses (visit_id, customer_id, attempt_no, dtmf_input, response_type, raw_message, agent_reply, recorded_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (visit_id, customer_id, attempt_no, dtmf_input, response_type, raw_message, agent_reply, _now_iso()),
            )

    def mark_customer_dnd(self, customer_id: str) -> None:
        now = _now_iso()
        if self.backend == "real":
            self._execute(
                "UPDATE customers SET do_not_call = TRUE, dnd_updated_at = NOW() WHERE customer_id = ?",
                (customer_id,),
            )
        else:
            self._execute(
                "UPDATE customers SET do_not_call = 1, dnd_updated_at = ? WHERE customer_id = ?",
                (now, customer_id),
            )

    def update_visit(
        self,
        visit_id: str,
        status: str,
        landmark: str | None = None,
        problem_summary: str | None = None,
        increment_retry: bool = False,
    ) -> None:
        now = _now_iso()
        if increment_retry:
            self._execute(
                "UPDATE visits SET status = ?, retry_count = retry_count + 1, landmark = COALESCE(?, landmark), problem_summary = COALESCE(?, problem_summary), updated_at = ? WHERE visit_id = ?",
                (status, landmark, problem_summary, now, visit_id),
            )
        else:
            self._execute(
                "UPDATE visits SET status = ?, landmark = COALESCE(?, landmark), problem_summary = COALESCE(?, problem_summary), updated_at = ? WHERE visit_id = ?",
                (status, landmark, problem_summary, now, visit_id),
            )

    def list_technicians(self) -> list[dict[str, Any]]:
        rows = self._fetchall("SELECT technician_id, name, phone, skills FROM technicians WHERE active = ? ORDER BY technician_id", (True if self.backend == "real" else 1,))
        for r in rows:
            if isinstance(r["skills"], str):
                r["skills"] = json.loads(r["skills"])
        return rows

    def get_available_technicians(self, visit_date: str, time_slot: str, appliance: str | None = None, exclude_visit_id: str | None = None) -> list[dict[str, Any]]:
        """Check live availability against both final_schedule and active original bookings.

        A slot counts as occupied if either:
        - A row already exists in final_schedule for (technician_id, visit_date, time_slot), OR
        - An uncancelled/non-released visit holds that (technician_id, time_slot).
        """
        techs = self.list_technicians()
        booked_rows = self._fetchall(
            """SELECT technician_id FROM final_schedule WHERE visit_date = ? AND time_slot = ?""",
            (visit_date, time_slot),
        )
        occupied = {r["technician_id"] for r in booked_rows}

        active_visit_rows = self._fetchall(
            """SELECT assigned_technician_id, visit_id FROM visits
               WHERE visit_date = ? AND booked_slot = ?
                 AND status IN ('BOOKED', 'CONFIRMED', 'RESCHEDULED', 'NO_ANSWER_HOLD')""",
            (visit_date, time_slot),
        )
        for r in active_visit_rows:
            if r["visit_id"] != exclude_visit_id:
                occupied.add(r["assigned_technician_id"])

        free = [t for t in techs if t["technician_id"] not in occupied]
        if appliance:
            # Prefer technicians skilled in the requested appliance first.
            free.sort(key=lambda t: (0 if appliance in t["skills"] else 1, t["technician_id"]))
        return free

    def get_open_slots(self, visit_date: str, time_slots: list[str], appliance: str | None = None) -> list[str]:
        return [s for s in time_slots if self.get_available_technicians(visit_date, s, appliance=appliance)]

    def commit_schedule_entry(
        self,
        visit_date: str,
        technician_id: str,
        time_slot: str,
        visit_id: str,
        customer_id: str,
        source_type: str,
        schedule_status: str,
        appliance: str,
        landmark: str | None,
        decision_reason: str,
    ) -> None:
        """Insert a schedule row — DB UNIQUE constraint blocks any double-booking."""
        try:
            if self.backend == "real":
                self._execute(
                    """INSERT INTO final_schedule (
                           visit_date, technician_id, time_slot, visit_id, customer_id,
                           source_type, schedule_status, appliance, landmark, decision_reason
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (visit_date, technician_id, time_slot, visit_id, customer_id, source_type, schedule_status, appliance, landmark, decision_reason),
                )
            else:
                self._execute(
                    """INSERT INTO final_schedule (
                           visit_date, technician_id, time_slot, visit_id, customer_id,
                           source_type, schedule_status, appliance, landmark, decision_reason, created_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (visit_date, technician_id, time_slot, visit_id, customer_id, source_type, schedule_status, appliance, landmark, decision_reason, _now_iso()),
                )
        except Exception as exc:
            msg = str(exc).lower()
            if "unique" in msg or "duplicate" in msg:
                raise SlotAlreadyBookedError(
                    f"Double-booking blocked for technician={technician_id}, date={visit_date}, slot={time_slot}"
                ) from exc
            raise

    def pop_best_waitlist_customer(
        self,
        visit_date: str,
        freed_slot: str,
        technician_skills: list[str],
    ) -> dict[str, Any] | None:
        """Pick highest-priority waiting list customer eligible for the freed slot & tech skills."""
        candidates = self._fetchall(
            """SELECT w.*, c.name AS customer_name, c.phone AS customer_phone, c.do_not_call
               FROM waiting_list w
               JOIN customers c ON c.customer_id = w.customer_id
               WHERE w.visit_date = ? AND w.status = 'WAITING'
               ORDER BY w.priority_rank ASC""",
            (visit_date,),
        )
        # Filter out DND customers and prioritize exact slot + skill match first.
        eligible = [c for c in candidates if not bool(c["do_not_call"])]
        if not eligible:
            return None

        exact_match = [
            c for c in eligible
            if c["preferred_slot"] == freed_slot and c["appliance"] in technician_skills
        ]
        if exact_match:
            return exact_match[0]

        skill_match = [c for c in eligible if c["appliance"] in technician_skills]
        if skill_match:
            return skill_match[0]

        return None

    def assign_waitlist_to_freed_slot(
        self,
        waitlist_entry: dict[str, Any],
        visit_date: str,
        technician_id: str,
        freed_slot: str,
        reason: str,
    ) -> str:
        """Create a synthetic visit record for the waitlist customer and lock it in final_schedule."""
        new_visit_id = f"V-{waitlist_entry['waitlist_id']}"
        now = _now_iso()
        if self.backend == "real":
            self._execute(
                """INSERT INTO visits (visit_id, customer_id, visit_date, appliance, booked_slot, assigned_technician_id, status, landmark, problem_summary)
                   VALUES (?, ?, ?, ?, ?, ?, 'CONFIRMED', ?, ?)""",
                (new_visit_id, waitlist_entry["customer_id"], visit_date, waitlist_entry["appliance"], freed_slot, technician_id, waitlist_entry.get("landmark"), waitlist_entry.get("problem_summary")),
            )
        else:
            self._execute(
                """INSERT INTO visits (visit_id, customer_id, visit_date, appliance, booked_slot, assigned_technician_id, status, landmark, problem_summary, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'CONFIRMED', ?, ?, ?)""",
                (new_visit_id, waitlist_entry["customer_id"], visit_date, waitlist_entry["appliance"], freed_slot, technician_id, waitlist_entry.get("landmark"), waitlist_entry.get("problem_summary"), now),
            )
        self.commit_schedule_entry(
            visit_date=visit_date,
            technician_id=technician_id,
            time_slot=freed_slot,
            visit_id=new_visit_id,
            customer_id=waitlist_entry["customer_id"],
            source_type="WAITLIST_BACKFILL",
            schedule_status="CONFIRMED",
            appliance=waitlist_entry["appliance"],
            landmark=waitlist_entry.get("landmark"),
            decision_reason=reason,
        )
        self._execute(
            "UPDATE waiting_list SET status = 'ASSIGNED', assigned_visit_id = ? WHERE waitlist_id = ?",
            (new_visit_id, waitlist_entry["waitlist_id"]),
        )
        return new_visit_id

    def query_tomorrows_schedule(self, visit_date: str) -> list[dict[str, Any]]:
        """The exact required SQL query: tomorrow's schedule ordered by technician."""
        return self._fetchall(
            """SELECT
                   t.technician_id,
                   t.name AS technician_name,
                   fs.time_slot,
                   fs.visit_id,
                   c.name AS customer_name,
                   fs.appliance,
                   fs.landmark,
                   fs.source_type,
                   fs.schedule_status,
                   fs.decision_reason
               FROM final_schedule fs
               JOIN technicians t ON t.technician_id = fs.technician_id
               JOIN customers c   ON c.customer_id   = fs.customer_id
               WHERE fs.visit_date = ?
               ORDER BY t.technician_id, fs.time_slot""",
            (visit_date,),
        )

    def get_call_responses(self, visit_id: str | None = None) -> list[dict[str, Any]]:
        if visit_id:
            return self._fetchall("SELECT * FROM call_responses WHERE visit_id = ? ORDER BY response_id", (visit_id,))
        return self._fetchall("SELECT * FROM call_responses ORDER BY visit_id, response_id")

    def get_dnd_customers(self) -> list[dict[str, Any]]:
        flag = True if self.backend == "real" else 1
        return self._fetchall("SELECT customer_id, name, phone, dnd_updated_at FROM customers WHERE do_not_call = ?", (flag,))

    # --- MongoDB (or JSON fallback) document store methods ---

    def save_call_log(self, document: dict[str, Any]) -> None:
        doc = {**document, "created_at": document.get("created_at") or _now_iso()}
        if self.backend == "real":
            self._mongo_col.insert_one(doc)
            return
        docs = json.loads(self._mongo_file.read_text(encoding="utf-8"))
        docs.append(doc)
        self._mongo_file.write_text(json.dumps(docs, indent=2, ensure_ascii=False), encoding="utf-8")

    def get_all_call_logs(self) -> list[dict[str, Any]]:
        if self.backend == "real":
            return list(self._mongo_col.find({}, {"_id": 0}))
        return json.loads(self._mongo_file.read_text(encoding="utf-8"))

    def find_human_handoff_logs(self) -> list[dict[str, Any]]:
        """The exact required MongoDB query: find cases sent to a human."""
        if self.backend == "real":
            return list(
                self._mongo_col.find(
                    {"decision_log.human_handoff": True},
                    {"_id": 0},
                ).sort([("decision_log.priority", 1), ("created_at", 1)])
            )
        docs = self.get_all_call_logs()
        matched = [d for d in docs if d.get("decision_log", {}).get("human_handoff") is True]
        matched.sort(key=lambda d: (d.get("decision_log", {}).get("priority", "P9"), d.get("created_at", "")))
        return matched
