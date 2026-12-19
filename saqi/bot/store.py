"""SQLite storage. Phone numbers are never stored: a farm is keyed by SHA-256(salt + number).

Tables
  farms     id, phone_hash, language, stage, profile (JSON), meter (JSON), created_at, updated_at
  readings  farm_id, type (meter|ec), value, raw, confidence, confirmed, simulated, timestamp
  messages  farm_id, direction (in|out), kind, text, latency_ms, timestamp
  events    farm_id, type, detail (JSON), timestamp

Images are never stored (only "[photo]" in messages). Location pins are rounded to 0.01°
(about 1 km) before they reach the profile, and stored in messages only as "[location]".
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS farms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone_hash TEXT NOT NULL UNIQUE,
    language TEXT,
    stage TEXT NOT NULL,
    profile TEXT NOT NULL DEFAULT '{}',
    meter TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    farm_id INTEGER NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
    type TEXT NOT NULL CHECK (type IN ('meter', 'ec')),
    value REAL,
    raw TEXT,
    confidence REAL,
    confirmed INTEGER NOT NULL DEFAULT 0,
    simulated INTEGER NOT NULL DEFAULT 0,
    timestamp REAL NOT NULL,
    original_value REAL,  -- meter readings: as shown on the meter; `value` is in m3
    unit TEXT             -- "m3" | "l" | "us_gal"
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    farm_id INTEGER NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    kind TEXT NOT NULL DEFAULT 'text',
    text TEXT,
    latency_ms INTEGER,
    timestamp REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    farm_id INTEGER REFERENCES farms(id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '{}',
    timestamp REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_readings_farm ON readings(farm_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_messages_farm ON messages(farm_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_events_farm ON events(farm_id, timestamp);
"""


def normalize_phone(raw: str) -> str:
    """'whatsapp:+999 00-000 0001' -> '+999000000001'."""
    raw = (raw or "").strip()
    if raw.lower().startswith("whatsapp:"):
        raw = raw[len("whatsapp:"):]
    digits = re.sub(r"\D", "", raw)
    if not digits:
        raise ValueError("no digits in phone number")
    return "+" + digits


def phone_hash(raw_phone: str, salt: str) -> str:
    """SHA-256 of salt + normalised sender, hex. The sender itself is never stored.

    `raw_phone` is a phone number (WhatsApp), "telegram:<user id>" or "web:<name>". The last two
    keep their prefix so they can never collide with a phone number.
    """
    if not salt:
        raise ValueError("a salt is required to hash phone numbers")
    keep = raw_phone.startswith(("telegram:", "web:"))
    sender = raw_phone if keep else normalize_phone(raw_phone)
    return hashlib.sha256((salt + sender).encode("utf-8")).hexdigest()


@dataclass
class Farm:
    id: int
    phone_hash: str
    language: str | None
    stage: str
    profile: dict[str, Any] = field(default_factory=dict)
    meter: dict[str, Any] = field(default_factory=dict)
    created_at: float = 0.0

    @property
    def lang(self) -> str:
        return self.language or "en"


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            if self.path != ":memory:":
                self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.executescript(SCHEMA)
            self._migrate()

    def _migrate(self) -> None:
        """Add columns that older database files don't have."""
        have = {r["name"] for r in self._conn.execute("PRAGMA table_info(readings)")}
        for column, type_ in (("original_value", "REAL"), ("unit", "TEXT")):
            if column not in have:
                self._conn.execute(f"ALTER TABLE readings ADD COLUMN {column} {type_}")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    # -- farms ----------------------------------------------------------------------------------

    @staticmethod
    def _farm(row: sqlite3.Row) -> Farm:
        return Farm(
            id=row["id"],
            phone_hash=row["phone_hash"],
            language=row["language"],
            stage=row["stage"],
            profile=json.loads(row["profile"] or "{}"),
            meter=json.loads(row["meter"] or "{}"),
            created_at=row["created_at"],
        )

    def get_farm(self, phone_hash_: str) -> Farm | None:
        rows = self.query("SELECT * FROM farms WHERE phone_hash = ?", (phone_hash_,))
        return self._farm(rows[0]) if rows else None

    def get_farm_by_id(self, farm_id: int) -> Farm | None:
        rows = self.query("SELECT * FROM farms WHERE id = ?", (farm_id,))
        return self._farm(rows[0]) if rows else None

    def create_farm(self, phone_hash_: str, language: str | None, stage: str) -> Farm:
        now = time.time()
        cur = self._exec(
            "INSERT INTO farms (phone_hash, language, stage, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (phone_hash_, language, stage, now, now),
        )
        return Farm(id=cur.lastrowid, phone_hash=phone_hash_, language=language, stage=stage,
                    created_at=now)

    def save_farm(self, farm: Farm) -> None:
        self._exec(
            "UPDATE farms SET language = ?, stage = ?, profile = ?, meter = ?, updated_at = ? "
            "WHERE id = ?",
            (
                farm.language,
                farm.stage,
                json.dumps(farm.profile, ensure_ascii=False, sort_keys=True),
                json.dumps(farm.meter, ensure_ascii=False, sort_keys=True),
                time.time(),
                farm.id,
            ),
        )

    def delete_farm(self, farm_id: int) -> None:
        """DELETE command: the farm and every reading, message and event linked to it."""
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                for table in ("readings", "messages", "events"):
                    self._conn.execute(f"DELETE FROM {table} WHERE farm_id = ?", (farm_id,))
                self._conn.execute("DELETE FROM farms WHERE id = ?", (farm_id,))
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def clear_readings(self, farm_id: int) -> None:
        self._exec("DELETE FROM readings WHERE farm_id = ?", (farm_id,))

    def list_farms(self) -> list[Farm]:
        return [self._farm(r) for r in self.query("SELECT * FROM farms ORDER BY id")]

    # -- readings, messages, events -------------------------------------------------------------

    def add_reading(
        self,
        farm_id: int,
        type_: str,
        value: float | None,
        raw: str | None = None,
        confidence: float | None = None,
        confirmed: bool = False,
        simulated: bool = False,
        original_value: float | None = None,
        unit: str | None = None,
    ) -> int:
        cur = self._exec(
            "INSERT INTO readings (farm_id, type, value, raw, confidence, confirmed, simulated, "
            "timestamp, original_value, unit) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (farm_id, type_, value, raw, confidence, int(confirmed), int(simulated), time.time(),
             original_value, unit),
        )
        return int(cur.lastrowid)

    def confirm_reading(self, reading_id: int) -> None:
        self._exec("UPDATE readings SET confirmed = 1 WHERE id = ?", (reading_id,))

    def readings(self, farm_id: int) -> list[sqlite3.Row]:
        return self.query("SELECT * FROM readings WHERE farm_id = ? ORDER BY id", (farm_id,))

    def add_message(
        self,
        farm_id: int,
        direction: str,
        text: str | None,
        kind: str = "text",
        latency_ms: int | None = None,
        timestamp: float | None = None,
    ) -> None:
        self._exec(
            "INSERT INTO messages (farm_id, direction, kind, text, latency_ms, timestamp) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (farm_id, direction, kind, text, latency_ms, timestamp or time.time()),
        )

    def messages(self, farm_id: int) -> list[sqlite3.Row]:
        return self.query("SELECT * FROM messages WHERE farm_id = ? ORDER BY id", (farm_id,))

    def add_event(self, farm_id: int | None, type_: str, detail: dict | None = None) -> None:
        self._exec(
            "INSERT INTO events (farm_id, type, detail, timestamp) VALUES (?, ?, ?, ?)",
            (farm_id, type_, json.dumps(detail or {}, ensure_ascii=False, default=str),
             time.time()),
        )

    def events(self, farm_id: int | None = None, type_: str | None = None) -> list[sqlite3.Row]:
        sql, params = "SELECT * FROM events WHERE 1=1", []
        if farm_id is not None:
            sql += " AND farm_id = ?"
            params.append(farm_id)
        if type_ is not None:
            sql += " AND type = ?"
            params.append(type_)
        return self.query(sql + " ORDER BY id", tuple(params))
