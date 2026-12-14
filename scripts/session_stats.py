"""Per-tester numbers for Milestone 3, read from the bot's SQLite database.

    uv run python scripts/session_stats.py                    # every farm in the database
    uv run python scripts/session_stats.py --farms 3 5        # Tester 1 = farm 3, Tester 2 = farm 5
    uv run python scripts/session_stats.py --farms 3 5 --out docs/testing/session_stats.md

Farm ids are internal numbers (no phone numbers anywhere). Run it with no arguments first to
see which farm id belongs to which session (language, start time, number of messages).
Export before a tester sends DELETE: DELETE erases their data, and with it these numbers.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from saqi.bot.store import Store  # noqa: E402
from saqi.env import load_dotenv  # noqa: E402

UAE = ZoneInfo("Asia/Dubai")
SUCCESS = {"reading_pending", "reading_accepted"}


@dataclass
class Stats:
    label: str
    farm_id: int
    language: str
    started: str
    farm_type: str
    messages_in: int
    messages_out: int
    photos: int
    readings_read: int
    readings_confirmed: int
    simulated_days: int
    ec_values: int
    retakes: int
    corrected: int
    guard_failures: int
    llm_replies: int
    template_replies: int
    errors: int
    latency_avg_s: float | None
    latency_median_s: float | None
    photo_latency_median_s: float | None


def first_reply_latencies(messages: list) -> list[tuple[str, float]]:
    """(inbound kind, seconds to the first reply) for each inbound message that got a reply."""
    out: list[tuple[str, float]] = []
    pending_kind: str | None = None
    for m in messages:
        if m["direction"] == "in":
            pending_kind = m["kind"]
        elif pending_kind is not None and m["latency_ms"] is not None:
            out.append((pending_kind, m["latency_ms"] / 1000.0))
            pending_kind = None
    return out


def corrected_retakes(events: list) -> int:
    """Retakes that were followed by a successful read of the next photo of the same type."""
    n, waiting = 0, {"meter": False, "ec": False}
    current = "meter"
    for e in events:
        detail = json.loads(e["detail"] or "{}")
        if e["type"] == "photo_received":
            current = detail.get("type", "meter")
        elif e["type"] == "retake_requested":
            waiting[current] = True
        elif e["type"] in SUCCESS and waiting.get(current):
            n += 1
            waiting[current] = False
    return n


def farm_stats(store: Store, farm_id: int, label: str) -> Stats | None:
    farm = store.get_farm_by_id(farm_id)
    if farm is None:
        return None
    msgs = store.messages(farm_id)
    events = store.events(farm_id)
    types = [e["type"] for e in events]
    builds = [json.loads(e["detail"])["source"] for e in events if e["type"] == "reply_built"]
    lat = first_reply_latencies(msgs)
    all_lat = [s for _, s in lat]
    photo_lat = [s for kind, s in lat if kind == "image"]
    ec_events = [json.loads(e["detail"]) for e in events if e["type"] == "ec_set"]
    confirmed = [e for e in events if e["type"] == "reading_confirmed"]
    return Stats(
        label=label,
        farm_id=farm_id,
        language=farm.lang,
        started=datetime.fromtimestamp(farm.created_at, UAE).strftime("%Y-%m-%d %H:%M"),
        farm_type="demo" if farm.profile.get("demo") else ("own farm" if farm.profile.get("crop")
                                                            else "not set up"),
        messages_in=sum(1 for m in msgs if m["direction"] == "in"),
        messages_out=sum(1 for m in msgs if m["direction"] == "out"),
        photos=sum(1 for m in msgs if m["direction"] == "in" and m["kind"] == "image"),
        readings_read=sum(1 for t in types if t in SUCCESS),
        readings_confirmed=len(confirmed) + types.count("reading_accepted"),
        simulated_days=types.count("simulated_day"),
        ec_values=len(ec_events),
        retakes=types.count("retake_requested"),
        corrected=corrected_retakes(events),
        guard_failures=types.count("guard_failure"),
        llm_replies=builds.count("llm"),
        template_replies=builds.count("template"),
        errors=types.count("error"),
        latency_avg_s=statistics.fmean(all_lat) if all_lat else None,
        latency_median_s=statistics.median(all_lat) if all_lat else None,
        photo_latency_median_s=statistics.median(photo_lat) if photo_lat else None,
    )


def _s(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.1f} s"


def render(rows: list[Stats]) -> str:
    head = ("| Tester | Lang | Started (UAE) | Farm | Msgs in/out | Photos | Read OK | "
            "Accepted | Simulated days | EC values | Retakes | Corrected | Guard failures | "
            "LLM/template replies | Errors | Avg reply | Median reply | Median photo reply |")
    sep = "|" + "---|" * (head.count("|") - 1)
    lines = [head, sep]
    for r in rows:
        lines.append(
            f"| {r.label} | {r.language} | {r.started} | {r.farm_type} | "
            f"{r.messages_in}/{r.messages_out} | {r.photos} | {r.readings_read} | "
            f"{r.readings_confirmed} | {r.simulated_days} | {r.ec_values} | {r.retakes} | "
            f"{r.corrected} | {r.guard_failures} | {r.llm_replies}/{r.template_replies} | "
            f"{r.errors} | {_s(r.latency_avg_s)} | {_s(r.latency_median_s)} | "
            f"{_s(r.photo_latency_median_s)} |"
        )
    notes = [
        "",
        "- *Read OK*: photos the reader read and validation passed (first readings still "
        "waiting for YES included).",
        "- *Accepted*: readings confirmed with YES, plus later photos accepted directly.",
        "- *Corrected*: retake requests followed by a successful read of the next photo.",
        "- *Guard failures*: generated replies the number-grounding guard rejected "
        "(the template was sent instead).",
        "- Latency: from receiving a message to handing the first reply to Twilio or Telegram.",
    ]
    return "\n".join(lines + notes) + "\n"


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--db", default=os.environ.get("SAQI_BOT_DB", ".cache/saqi/bot.sqlite3"))
    p.add_argument("--farms", type=int, nargs="*", help="farm ids, in tester order")
    p.add_argument("--out", type=Path, help="also write the table to this Markdown file")
    args = p.parse_args(argv)
    if not Path(args.db).exists():
        print(f"No database at {args.db}", file=sys.stderr)
        return 1
    store = Store(args.db)
    if args.farms:
        ids = args.farms
        labels = [f"Tester {i}" for i in range(1, len(ids) + 1)]
    else:
        ids = [f.id for f in store.list_farms()]
        labels = [f"Farm {i}" for i in ids]
    rows = [s for i, label in zip(ids, labels, strict=True)
            if (s := farm_stats(store, i, label)) is not None]
    missing = sorted(set(ids) - {r.farm_id for r in rows})
    text = render(rows)
    if missing:
        text += f"\nNot found (deleted?): farm ids {missing}\n"
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("# Session statistics\n\n" + text, encoding="utf-8")
        print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
