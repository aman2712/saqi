"""Command-line demo of the water-need engine.

    python -m saqi.demo --palms 200 --spacing 8 --crop date_palm --ecw 6 \
        --irrigation drip --pumped 41 --pump-flow 15

Prints every step and every assumption. Add --et0 4.2 to skip the network.
"""

from __future__ import annotations

import argparse
import sys

from saqi.config import get_crop, load_crops, load_defaults
from saqi.et0 import ET0Error, ET0Forecast, fetch_et0
from saqi.water_need import WaterNeedInput, WaterNeedReport, compute_water_need


def build_parser() -> argparse.ArgumentParser:
    d = load_defaults()
    p = argparse.ArgumentParser(prog="python -m saqi.demo", description=__doc__.split("\n")[0])
    p.add_argument("--crop", default="date_palm", choices=sorted(load_crops()))
    p.add_argument("--stage", default="mid", choices=["ini", "mid", "end"])
    area = p.add_mutually_exclusive_group()
    area.add_argument("--area", type=float, help="planted area in m2")
    area.add_argument("--palms", type=int, help="number of palms (area = palms x spacing^2)")
    p.add_argument("--spacing", type=float, default=d.palm_spacing_m, help="palm spacing in m")
    p.add_argument("--ecw", type=float, help="well-water salinity ECw in dS/m")
    p.add_argument("--irrigation", default="drip", choices=sorted(d.irrigation_methods))
    p.add_argument("--pumped", type=float, help="water pumped today in m3 (from the meter)")
    p.add_argument("--pump-flow", type=float, help="pump flow rate Q in m3/h")
    p.add_argument("--et0", type=float, help="manual ET0 in mm/day (skips Open-Meteo)")
    p.add_argument("--lat", type=float, default=d.location.latitude)
    p.add_argument("--lon", type=float, default=d.location.longitude)
    return p


def _hm(hours: float) -> str:
    total_min = round(hours * 60)
    return f"{total_min // 60} h {total_min % 60:02d} min"


def render(r: WaterNeedReport, forecast: ET0Forecast | None) -> str:
    out: list[str] = []
    add = out.append
    add("=" * 72)
    add(f"SAQI water-need breakdown: {r.crop_name}, stage '{r.stage}', {r.irrigation} irrigation")
    add("=" * 72)
    add("\n1. Reference evapotranspiration (ET0)")
    add(f"   ET0 today = {r.et0_mm:.2f} mm/day   [{r.et0_source}]")
    if forecast:
        week = ", ".join(
            f"{d.day.strftime('%a %d')}: {d.et0_mm:.2f}" for d in forecast.days if d.et0_mm
        )
        add(f"   7-day forecast (mm/day): {week}")
    add("\n2. Crop water use (ETc = Kc x ET0)            [FAO-56 eq. 56]")
    verified = "verified" if r.kc_verified else "NOT VERIFIED"
    add(f"   Kc = {r.kc:.2f} ({verified}, FAO-56 Table 12)")
    if r.kc_note:
        add(f"   note: {r.kc_note}")
    add(f"   ETc = {r.kc:.2f} x {r.et0_mm:.2f} = {r.etc_mm:.2f} mm/day")
    add("\n3. Area and net volume (1 mm over 1 m2 = 1 litre)")
    add(f"   A = {r.area_formula}")
    add(
        f"   Net = {r.etc_mm:.2f} mm x {r.area_m2:,.0f} m2 = {r.net_litres:,.0f} L "
        f"= {r.net_litres / 1000:,.1f} m3"
    )
    add("\n4. Salt-flushing water (leaching requirement)  [FAO-29]")
    if r.leaching is None:
        add("   No ECw given: skipped (LR = 0).")
    else:
        add(f"   method: {r.leaching.method}   formula: {r.leaching.formula}")
        if r.leaching.lr is not None:
            add(f"   LR = {r.leaching.lr:.3f}  ->  {r.leaching.message}")
        else:
            add(f"   STATUS: {r.leaching.status.upper()}  ->  {r.leaching.message}")
    if r.ece_estimated is not None:
        add(f"   Estimated long-run soil salinity ECe = 1.5 x ECw = {r.ece_estimated:.1f} dS/m")
        if r.expected_yield_percent is not None:
            add(
                f"   Expected relative yield at that ECe: {r.expected_yield_percent:.0f} %  "
                "[Y = 100 - b(ECe - a), FAO-29 eq. 10]"
            )
    add("\n5. Gross water need  W = ETc x A / ((1 - LR) x efficiency)")
    add(
        f"   efficiency ({r.irrigation}) = {r.efficiency:.2f}  "
        "[ASSUMPTION, see docs/assumptions.md]"
    )
    if r.gross_m3 is None:
        add("   Not computed: water is too saline for this crop at any leaching level.")
    else:
        add(
            f"   W = {r.net_litres:,.0f} L / ((1 - {r.lr_applied:.3f}) x {r.efficiency:.2f}) "
            f"= {r.gross_litres:,.0f} L = {r.gross_m3:,.1f} m3/day"
        )
    add("\n6. Compared with the meter")
    if r.pumped_m3 is None:
        add("   No pumped volume given.")
    elif r.over_irrigation is not None and r.gross_m3 is not None:
        word = "OVER" if r.over_irrigation > 0 else "UNDER"
        add(
            f"   Pumped {r.pumped_m3:,.1f} m3 vs needed {r.gross_m3:,.1f} m3  ->  "
            f"{word}-irrigation of {abs(r.over_irrigation):.0%}"
        )
    if r.pump_flow_m3_per_h:
        if r.run_time_hours is not None:
            add(
                f"   Recommended pump run time at Q = {r.pump_flow_m3_per_h:g} m3/h: "
                f"{_hm(r.run_time_hours)} ({r.run_time_hours:.2f} h)"
            )
        if r.pumped_run_time_hours is not None:
            add(f"   (What was pumped corresponds to {_hm(r.pumped_run_time_hours)}.)")
    if r.warnings:
        add("\nWarnings")
        for w in r.warnings:
            add(f"   ! {w}")
    add("\nAssumptions: Kc not yet adjusted for Liwa's arid climate (FAO-56 eq. 62); no rainfall;")
    add("full-cover area used for drip. All constants and sources: docs/assumptions.md")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    crop = get_crop(args.crop)
    forecast: ET0Forecast | None = None
    if args.et0 is not None:
        et0, source = args.et0, "manual --et0 value"
    else:
        try:
            forecast = fetch_et0(args.lat, args.lon)
        except ET0Error as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        et0, source = forecast.today_et0_mm, f"{forecast.source}, {forecast.today.isoformat()}"
    if args.area is None and args.palms is None:
        print("ERROR: give --area or --palms", file=sys.stderr)
        return 2
    report = compute_water_need(
        WaterNeedInput(
            crop=crop,
            et0_mm=et0,
            et0_source=source,
            irrigation=args.irrigation,
            ecw_ds_m=args.ecw,
            area_m2=args.area,
            palms=args.palms,
            spacing_m=args.spacing,
            stage=args.stage,
            pumped_m3=args.pumped,
            pump_flow_m3_per_h=args.pump_flow,
        )
    )
    print(render(report, forecast))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
