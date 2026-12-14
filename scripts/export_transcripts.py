"""Export chosen conversations as anonymised Markdown for the Milestone 3 evidence.

    uv run python scripts/session_stats.py               # find the farm ids first
    uv run python scripts/export_transcripts.py --farms 3 5
    -> docs/testing/transcripts/tester_1.md, tester_2.md

What goes in: every message in order (time since the first message), the bot's replies, the
readings extracted from photos, and the engine numbers behind each piece of advice.
What never goes in: phone numbers (the database has none), names, images (never stored).
Typed text is scrubbed of anything that looks like a phone number or an e-mail address.
Export before a tester sends DELETE.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from saqi.bot.store import Store  # noqa: E402
from saqi.env import load_dotenv  # noqa: E402

UAE = ZoneInfo("Asia/Dubai")
OUT_DIR = Path("docs/testing/transcripts")
_PHONE = re.compile(r"(?:\+|00)\d[\d\s().-]{7,}\d")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_INVISIBLE = re.compile("[‎‏⁦-⁩]")


def scrub(text: str | None) -> str:
    text = _INVISIBLE.sub("", text or "")
    text = _PHONE.sub("[number removed]", text)
    return _EMAIL.sub("[email removed]", text)


def _mmss(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _quote(text: str) -> str:
    return "\n".join("> " + line if line else ">" for line in text.splitlines()) or ">"


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:,.3f}".rstrip("0").rstrip(".")
    return str(v)


def export_farm(store: Store, farm_id: int, label: str) -> str | None:
    farm = store.get_farm_by_id(farm_id)
    if farm is None:
        return None
    msgs = store.messages(farm_id)
    events = store.events(farm_id)
    readings = store.readings(farm_id)
    t0 = msgs[0]["timestamp"] if msgs else farm.created_at
    day = datetime.fromtimestamp(t0, UAE).strftime("%Y-%m-%d")
    p = farm.profile
    if p.get("demo"):
        farm_desc = "DEMO farm (simulated: Mezaira'a, 200 date palms, drip, ECw 6 dS/m, 15 m³/h)"
    elif p.get("crop"):
        size = f"{p['palms']} palms" if p.get("palms") else f"{_fmt(p.get('area_m2'))} m²"
        farm_desc = (f"own farm set up by the tester: {p['crop']}, {size}, {p.get('irrigation')},"
                     f" pump {_fmt(p.get('pump_flow'))} m³/h, location {p.get('location')}")
    else:
        farm_desc = "no farm set up"

    out = [
        f"# {label}: conversation transcript",
        "",
        f"- Date: {day} (UAE time); times below are minutes:seconds since the first message",
        f"- Language: {farm.lang}",
        f"- Farm: {farm_desc}",
        "- Anonymised: no phone number, name or image is stored by the bot. Photos appear as "
        "[photo]; the reading taken from each photo is listed under *Readings*.",
        "",
        "## Conversation",
        "",
    ]
    for m in msgs:
        rel = _mmss(m["timestamp"] - t0)
        if m["direction"] == "in":
            out.append(f"**{label}** ({rel}):")
        else:
            lat = (f", reply after {m['latency_ms'] / 1000:.1f} s"
                   if m["latency_ms"] is not None else "")
            out.append(f"**Saqi** ({rel}{lat}):")
        out.append(_quote(scrub(m["text"])))
        out.append("")

    out += ["## Readings", ""]
    if readings:
        out += ["| Time | Type | Value (m³ or dS/m) | On the meter | Digits as read | Confidence | "
                "Confirmed | Simulated |", "|---|---|---|---|---|---|---|---|"]
        for r in readings:
            conf = "" if r["confidence"] is None else f"{r['confidence']:.2f}"
            shown = ("" if r["original_value"] is None
                     else f"{_fmt(r['original_value'])} {r['unit']}")
            out.append(
                f"| {_mmss(r['timestamp'] - t0)} | {r['type']} | {_fmt(r['value'])} | {shown} | "
                f"{r['raw'] or ''} | {conf} | {'yes' if r['confirmed'] else 'no'} | "
                f"{'yes' if r['simulated'] else 'no'} |"
            )
    else:
        out.append("No readings.")
    out.append("")

    out += ["## Engine numbers behind each piece of advice", ""]
    analyses = [e for e in events if e["type"] == "analysis"]
    if analyses:
        for e in analyses:
            d = json.loads(e["detail"])
            out.append(f"- {_mmss(e['timestamp'] - t0)}: " + ", ".join(
                f"{k} = {_fmt(v)}" for k, v in d.items() if v is not None and k != "et0_source"))
            if d.get("et0_source"):
                out.append(f"  - ET0 source: {d['et0_source']}")
    else:
        out.append("None.")
    out.append("")

    out += ["## Photo checks and guard", ""]
    for e in events:
        d = json.loads(e["detail"])
        if e["type"] == "retake_requested":
            out.append(f"- {_mmss(e['timestamp'] - t0)}: retake requested "
                       f"(codes: {', '.join(c for c in d.get('codes', []) if c) or 'n/a'}; "
                       f"issues: {', '.join(d.get('issues', [])) or 'none'})")
        elif e["type"] == "guard_failure":
            out.append(f"- {_mmss(e['timestamp'] - t0)}: grounding guard rejected a generated "
                       f"reply ({'; '.join(d.get('problems', []))}); template sent instead")
        elif e["type"] == "error":
            out.append(f"- {_mmss(e['timestamp'] - t0)}: error ({d.get('kind')}); "
                       "the tester got an apology")
    if out[-1] == "":
        out.append("No retakes, guard failures or errors.")
    out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--db", default=os.environ.get("SAQI_BOT_DB", ".cache/saqi/bot.sqlite3"))
    p.add_argument("--farms", type=int, nargs="+", required=True,
                   help="farm ids in tester order (see scripts/session_stats.py)")
    p.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = p.parse_args(argv)
    if not Path(args.db).exists():
        print(f"No database at {args.db}", file=sys.stderr)
        return 1
    store = Store(args.db)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for i, farm_id in enumerate(args.farms, start=1):
        label = f"Tester {i}"
        md = export_farm(store, farm_id, label)
        if md is None:
            print(f"farm {farm_id}: not found (deleted?)", file=sys.stderr)
            continue
        path = args.out_dir / f"tester_{i}.md"
        path.write_text(md, encoding="utf-8")
        print(f"{label} (farm {farm_id}) -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
