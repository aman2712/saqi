"""Phone hashing and DELETE: no raw number is ever stored, and DELETE leaves nothing behind."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import PHONE, SALT, Harness, meter_reading

from saqi.bot.store import Store, normalize_phone, phone_hash


def test_phone_normalisation_and_hash() -> None:
    assert normalize_phone("whatsapp:+999 00-000 0001") == "+999000000001"
    a = phone_hash("whatsapp:+999000000001", SALT)
    assert a == phone_hash("+999 000 000 001", SALT)
    assert len(a) == 64 and int(a, 16) >= 0
    assert a != phone_hash("whatsapp:+999000000001", SALT + "x")  # the salt matters
    assert a != phone_hash("whatsapp:+999000000003", SALT)
    with pytest.raises(ValueError):
        phone_hash("whatsapp:+999000000001", "")


def test_no_raw_phone_number_in_the_database(h: Harness, tmp_path: Path) -> None:
    h.send("hello")
    h.send("1")
    h.send("DEMO")
    raw = (tmp_path / "bot.sqlite3").read_bytes()
    for wal in tmp_path.glob("bot.sqlite3-*"):
        raw += wal.read_bytes()
    assert b"999000000001" not in raw
    assert h.farm() is not None


def test_delete_wipes_everything(h: Harness, store: Store) -> None:
    h.send("hello")
    h.send("1")
    h.send("DEMO")
    h.meter.queue.append(meter_reading("48312"))
    h.send(image=True)
    h.send("YES")
    h.send("SIMULATE 41")
    farm = h.farm()
    assert farm is not None
    assert store.readings(farm.id) and store.messages(farm.id) and store.events(farm.id)

    replies = h.send("DELETE")
    assert "deleted" in replies[0].lower()
    assert h.farm() is None
    for table in ("farms", "readings", "messages"):
        assert store.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"] == 0, table
    # only the anonymous deletion marker remains: no farm id, no hash
    rows = store.query("SELECT * FROM events")
    assert [r["type"] for r in rows] == ["farm_deleted"] and rows[0]["farm_id"] is None


def test_delete_in_arabic_and_hindi(h: Harness) -> None:
    h.send("مرحبا")
    assert h.farm() is not None
    assert h.send("حذف")[0].startswith("‏🗑️")
    assert h.farm() is None
    h.send("नमस्ते", phone="whatsapp:+999000000004")
    h.send("हटाओ", phone="whatsapp:+999000000004")
    assert h.farm("whatsapp:+999000000004") is None


def test_delete_before_anything_stored(h: Harness, store: Store) -> None:
    assert "no data" in h.send("DELETE")[0].lower()
    assert store.query("SELECT COUNT(*) AS n FROM farms")[0]["n"] == 0


def test_a_guessed_delete_never_erases(h: Harness) -> None:
    from conftest import extraction

    h.send("hello")
    h.send("1")
    h.send("DEMO")
    h.llm.extractions["please forget about me"] = extraction(intent="delete")
    replies = h.send("please forget about me")
    assert "reply DELETE" in replies[0]
    assert h.farm() is not None


def test_phone_never_in_messages_or_events(h: Harness, store: Store) -> None:
    h.send("hello", phone=PHONE)
    dump = " ".join(str(tuple(r)) for t in ("farms", "messages", "events", "readings")
                    for r in store.query(f"SELECT * FROM {t}"))
    assert "999000000001" not in dump
