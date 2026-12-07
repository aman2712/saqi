"""Reference evapotranspiration (ET0, FAO-56 Penman-Monteith) from Open-Meteo.

Open-Meteo needs no API key. Responses are cached on disk once per day per location.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel

from saqi.config import load_defaults


class ET0Error(RuntimeError):
    """ET0 could not be fetched or parsed. Use a manual --et0 value instead."""


class ET0Day(BaseModel):
    day: date
    et0_mm: float | None


class ET0Forecast(BaseModel):
    latitude: float
    longitude: float
    today: date
    today_et0_mm: float
    days: list[ET0Day]
    source: str


def default_cache_dir() -> Path:
    return Path(os.environ.get("SAQI_CACHE_DIR", ".cache/saqi")) / "et0"


def parse_open_meteo(payload: dict, today: date) -> ET0Forecast:
    """Parse an Open-Meteo /v1/forecast response with daily=et0_fao_evapotranspiration."""
    try:
        daily = payload["daily"]
        times = daily["time"]
        values = daily["et0_fao_evapotranspiration"]
    except (KeyError, TypeError) as e:
        raise ET0Error(f"Unexpected Open-Meteo response, missing {e}") from e
    if payload.get("daily_units", {}).get("et0_fao_evapotranspiration", "mm") != "mm":
        raise ET0Error("Open-Meteo ET0 is not in mm")
    if len(times) != len(values):
        raise ET0Error("Open-Meteo time and ET0 arrays differ in length")
    days = [
        ET0Day(day=date.fromisoformat(t), et0_mm=None if v is None else float(v))
        for t, v in zip(times, values, strict=True)
    ]
    todays = [d for d in days if d.day == today]
    if not todays or todays[0].et0_mm is None:
        raise ET0Error(f"Open-Meteo response has no ET0 value for {today.isoformat()}")
    return ET0Forecast(
        latitude=float(payload.get("latitude", float("nan"))),
        longitude=float(payload.get("longitude", float("nan"))),
        today=today,
        today_et0_mm=todays[0].et0_mm,
        days=days,
        source="Open-Meteo forecast API (et0_fao_evapotranspiration)",
    )


def fetch_et0(
    latitude: float | None = None,
    longitude: float | None = None,
    *,
    cache_dir: Path | None = None,
    client: httpx.Client | None = None,
    today: date | None = None,
) -> ET0Forecast:
    """Today's ET0 and the 7-day forecast. Uses a daily disk cache; raises ET0Error if offline."""
    d = load_defaults()
    lat = d.location.latitude if latitude is None else latitude
    lon = d.location.longitude if longitude is None else longitude
    tz = ZoneInfo(d.location.timezone)
    today = today or datetime.now(tz).date()

    cache_dir = cache_dir or default_cache_dir()
    cache_file = cache_dir / f"{today.isoformat()}_{lat:.4f}_{lon:.4f}.json"
    if cache_file.exists():
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
        forecast = parse_open_meteo(payload, today)
        forecast.source += " [disk cache]"
        return forecast

    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "et0_fao_evapotranspiration",
        "timezone": d.location.timezone,
    }
    own_client = client is None
    http = client or httpx.Client(timeout=d.open_meteo_timeout_s)
    try:
        resp = http.get(d.open_meteo_base_url, params=params)
        resp.raise_for_status()
        payload = resp.json()
    except httpx.HTTPError as e:
        raise ET0Error(
            f"Could not reach Open-Meteo ({e.__class__.__name__}: {e}). "
            "Check the connection or pass a manual value with --et0."
        ) from e
    finally:
        if own_client:
            http.close()

    forecast = parse_open_meteo(payload, today)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(payload), encoding="utf-8")
    return forecast
