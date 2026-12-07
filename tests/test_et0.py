"""Open-Meteo parsing and caching, using a saved response. No network access."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from saqi.et0 import ET0Error, fetch_et0, parse_open_meteo

FIXTURE = Path(__file__).parent / "fixtures" / "open_meteo_sample.json"
SAMPLE = json.loads(FIXTURE.read_text())  # saved 2026-12-07 for Mezaira'a, Liwa
DAY = date(2026, 12, 7)


def test_parse_sample() -> None:
    f = parse_open_meteo(SAMPLE, DAY)
    assert f.today_et0_mm == pytest.approx(3.42)
    assert len(f.days) == 7
    assert f.days[1].day == date(2026, 12, 8) and f.days[1].et0_mm == pytest.approx(4.71)


def test_parse_missing_today() -> None:
    with pytest.raises(ET0Error):
        parse_open_meteo(SAMPLE, date(2030, 1, 1))


def test_parse_malformed() -> None:
    with pytest.raises(ET0Error):
        parse_open_meteo({"hourly": {}}, DAY)


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_uses_and_writes_cache(tmp_path: Path) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=SAMPLE)

    f1 = fetch_et0(
        23.145298, 53.798073, cache_dir=tmp_path, client=_mock_client(handler), today=DAY
    )
    f2 = fetch_et0(
        23.145298, 53.798073, cache_dir=tmp_path, client=_mock_client(handler), today=DAY
    )
    assert f1.today_et0_mm == f2.today_et0_mm == pytest.approx(3.42)
    assert len(calls) == 1  # second call served from the disk cache
    assert "disk cache" in f2.source
    q = calls[0].url.params
    assert q["daily"] == "et0_fao_evapotranspiration" and q["timezone"] == "Asia/Dubai"


def test_fetch_offline_raises_clear_error(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network", request=request)

    with pytest.raises(ET0Error, match="--et0"):
        fetch_et0(cache_dir=tmp_path, client=_mock_client(handler), today=DAY)
