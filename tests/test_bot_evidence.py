"""The evidence scripts: session statistics and anonymised transcripts."""

from __future__ import annotations

import sys
from pathlib import Path

from conftest import Harness, meter_reading

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import export_transcripts  # noqa: E402
import session_stats  # noqa: E402


def _session(h: Harness) -> int:
    h.send("hello")
    h.send("1")
    h.send("DEMO")
    h.meter.queue += [meter_reading(None, 0.2, ["glare"]), meter_reading("48312")]
    h.send(image=True)  # retake
    h.send(image=True)  # corrected
    h.send("YES")
    h.llm.phrases["daily"] = "{day_label}: {pumped} vs {need} ({diff_pct}). Run {run_time} at 6."
    h.send("SIMULATE 41")  # guard failure -> template
    h.send("EC 7.2")
    h.send("my number is +999 00 000 0009")
    return h.farm().id


def test_session_stats(h: Harness) -> None:
    farm_id = _session(h)
    s = session_stats.farm_stats(h.store, farm_id, "Tester 1")
    assert s is not None
    assert (s.photos, s.retakes, s.corrected, s.guard_failures) == (2, 1, 1, 1)
    assert s.simulated_days == 1 and s.ec_values == 1 and s.readings_confirmed == 1
    assert "Tester 1" in session_stats.render([s])


def test_transcript_is_anonymised(h: Harness) -> None:
    farm_id = _session(h)
    md = export_transcripts.export_farm(h.store, farm_id, "Tester 1")
    assert md is not None
    assert "# Tester 1: conversation transcript" in md
    assert "[photo]" in md and "48312" in md and "need_m3" in md
    assert "000 0009" not in md and "[number removed]" in md
    assert "grounding guard rejected" in md and "retake requested" in md
    assert "‏" not in md
