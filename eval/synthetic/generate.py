"""Seeded, reproducible synthetic water-meter photos for testing the meter reader.

    python eval/synthetic/generate.py --out data/synthetic --per-condition 30 --seed 42

Renders odometer counters (5-8 digit wheels: black whole-m3 wheels plus optional red decimal
wheels) on varied meter faces, with distractors (serial number, small dials, printed text).

Conditions (one per image):
  clean                 plain photo, reading expected
  rolling               last wheel caught mid-roll; label = the LOWER digit
  glare                 semi-transparent glare spot; digits still legible
  blur                  motion blur
  low_light             dark and noisy
  rotation_perspective  rotated and perspective-warped
  occluded              1-2 whole-m3 wheels fully covered -> expected needs_retake
  cropped               counter cut by the image edge -> expected needs_retake
  not_a_meter           clock, pressure gauge or random scene -> expected not_a_meter
  farm_bulk             large Woltman-type bulk meter as on a farm well (6-8 black wheels,
                        red pointer dials as distractors), outdoors, with 1-3 of: dust film,
                        harsh direct-sun glare, sand grains on the glass. Digits stay legible,
                        so a reading is expected. Added after the first evaluation run;
                        appended last, so earlier images are unchanged.

Output: <out>/images/*.png and <out>/labels.csv. Images are gitignored; this code is not.
Each image uses its own RNG seeded from (seed, index), so a given seed always gives the same files.
"""

from __future__ import annotations

import argparse
import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 640, 480
CONDITIONS = [
    "clean",
    "rolling",
    "glare",
    "blur",
    "low_light",
    "rotation_perspective",
    "occluded",
    "cropped",
    "not_a_meter",
    "farm_bulk",
]
RETAKE_CONDITIONS = {"occluded", "cropped", "not_a_meter"}
LABEL_FIELDS = [
    "filename",
    "true_reading",
    "raw_digits",
    "expected_needs_retake",
    "expected_not_a_meter",
    "condition_tags",
]


@dataclass
class Sample:
    image: Image.Image
    true_reading: str  # "" when a retake is expected
    raw_digits: str
    tags: list[str]
    expected_retake: bool
    expected_not_a_meter: bool


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    # Pillow's bundled font, so the output does not depend on fonts installed on the machine.
    return ImageFont.load_default(size=size)


def _rgb(rng: np.random.Generator, lo: int, hi: int) -> tuple[int, int, int]:
    return tuple(int(v) for v in rng.integers(lo, hi, size=3))  # type: ignore[return-value]


def _background(rng: np.random.Generator) -> Image.Image:
    base = np.array(_rgb(rng, 40, 200), dtype=np.float32)
    noise = rng.normal(0, rng.uniform(4, 18), size=(H, W, 1)).astype(np.float32)
    gy = np.linspace(-1, 1, H, dtype=np.float32)[:, None, None] * rng.uniform(-30, 30)
    arr = np.clip(base[None, None, :] + noise + gy, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def _draw_wheel(
    cell_w: int, cell_h: int, digit: int, roll: float, fg: tuple, bg: tuple, font_size: int
) -> Image.Image:
    """One counter wheel. roll in [0,1): fraction of the way from `digit` to `digit+1`."""
    cell = Image.new("RGB", (cell_w, cell_h), bg)
    d = ImageDraw.Draw(cell)
    font = _font(font_size)
    for k, dig in enumerate((digit, (digit + 1) % 10)):
        y_center = cell_h / 2 + (k - roll) * cell_h
        d.text((cell_w / 2, y_center), str(dig), fill=fg, font=font, anchor="mm")
    # cylinder shading: darker at top and bottom edges
    arr = np.asarray(cell, dtype=np.float32)
    shade = 1 - 0.35 * np.abs(np.linspace(-1, 1, cell_h, dtype=np.float32)) ** 2
    arr = arr * shade[:, None, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _render_meter(
    rng: np.random.Generator, black: str, red: str, roll: float
) -> tuple[Image.Image, list[tuple[int, int, int, int]]]:
    """Meter face with counter. Returns the image and the box of every wheel (x0, y0, x1, y1)."""
    img = _background(rng)
    d = ImageDraw.Draw(img)
    cx, cy = W // 2 + int(rng.integers(-40, 40)), H // 2 + int(rng.integers(-30, 30))
    r = int(rng.integers(170, 215))
    rim = _rgb(rng, 60, 180)
    face = _rgb(rng, 200, 255) if rng.random() < 0.7 else _rgb(rng, 150, 210)
    d.ellipse((cx - r - 14, cy - r - 14, cx + r + 14, cy + r + 14), fill=rim)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=face)

    n = len(black) + len(red)
    cell_w = int(min(44, (2 * r - 70) / n))
    cell_h = int(cell_w * rng.uniform(1.35, 1.6))
    gap = max(2, cell_w // 10)
    total_w = n * cell_w + (n - 1) * gap
    x0 = cx - total_w // 2
    y0 = cy - int(r * 0.35) - cell_h // 2
    d.rectangle((x0 - 8, y0 - 8, x0 + total_w + 8, y0 + cell_h + 8), fill=(25, 25, 25))

    dark_wheels = rng.random() < 0.4  # white digits on black wheels instead of black on white
    font_size = int(cell_h * 0.72)
    boxes: list[tuple[int, int, int, int]] = []
    for i, ch in enumerate(black + red):
        is_red = i >= len(black)
        if dark_wheels:
            fg, bg = (240, 240, 240), ((170, 20, 20) if is_red else (20, 20, 20))
        else:
            fg, bg = ((200, 20, 20) if is_red else (15, 15, 15)), (245, 245, 240)
        wheel_roll = roll if i == n - 1 else 0.0
        cell = _draw_wheel(cell_w, cell_h, int(ch), wheel_roll, fg, bg, font_size)
        x = x0 + i * (cell_w + gap)
        img.paste(cell, (x, y0))
        boxes.append((x, y0, x + cell_w, y0 + cell_h))

    text_col = tuple(int(c * 0.3) for c in face)
    small = _font(max(12, cell_h // 3))
    # "m" plus a raised small "3" (the bundled font has no superscript-3 glyph)
    mx, my = x0 + total_w + 14, y0 + cell_h // 2
    d.text((mx, my), "m", fill=text_col, font=small, anchor="lm")
    m_w = int(d.textlength("m", font=small))
    d.text(
        (mx + m_w + 1, my - cell_h // 8),
        "3",
        fill=text_col,
        font=_font(max(8, cell_h // 5)),
        anchor="lm",
    )
    serial = "".join(str(int(v)) for v in rng.integers(0, 10, size=8))
    d.text((cx, cy + int(r * 0.62)), f"No. {serial}", fill=text_col, font=small, anchor="mm")
    d.text(
        (cx, cy - int(r * 0.78)), "Qn 2.5  DN20  class B", fill=text_col, font=small, anchor="mm"
    )
    # small red pointer dials (distractors)
    for k in range(int(rng.integers(0, 4))):
        dx = cx - int(r * 0.45) + k * int(r * 0.32)
        dy = cy + int(r * 0.22)
        dr = int(r * 0.11)
        d.ellipse((dx - dr, dy - dr, dx + dr, dy + dr), outline=text_col, width=2)
        a = rng.uniform(0, 2 * math.pi)
        d.line((dx, dy, dx + dr * math.sin(a), dy - dr * math.cos(a)), fill=(200, 20, 20), width=3)
    return img, boxes


def _motion_blur(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    k = int(rng.integers(5, 11))
    angle = rng.uniform(0, math.pi)
    arr = np.asarray(img, dtype=np.float32)
    acc = np.zeros_like(arr)
    for t in range(k):
        s = t - k // 2
        dx, dy = round(s * math.cos(angle)), round(s * math.sin(angle))
        acc += np.roll(np.roll(arr, dy, axis=0), dx, axis=1)
    return Image.fromarray(np.clip(acc / k, 0, 255).astype(np.uint8), "RGB")


def _glare(
    img: Image.Image, rng: np.random.Generator, box: tuple[int, int, int, int]
) -> Image.Image:
    x0, y0, x1, y1 = box
    gx = rng.uniform(x0, x1)
    gy = rng.uniform(y0 - 20, y1 + 20)
    sx, sy = rng.uniform(40, 90), rng.uniform(20, 45)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    mask = np.exp(-(((xx - gx) / sx) ** 2 + ((yy - gy) / sy) ** 2))
    strength = rng.uniform(0.35, 0.55)  # leaves the digits legible
    arr = np.asarray(img, dtype=np.float32)
    arr = arr * (1 - strength * mask[..., None]) + 255 * strength * mask[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _low_light(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    arr = np.asarray(img, dtype=np.float32) / 255
    arr = (arr ** rng.uniform(1.3, 1.8)) * rng.uniform(0.3, 0.45) * 255
    arr += rng.normal(0, rng.uniform(4, 8), size=arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _perspective_coeffs(
    src: list[tuple[float, float]], dst: list[tuple[float, float]]
) -> list[float]:
    rows = []
    for (x, y), (u, v) in zip(dst, src, strict=True):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    a = np.array(rows, dtype=np.float64)
    b = np.array(src, dtype=np.float64).reshape(8)
    return list(np.linalg.solve(a, b))


def _rotate_perspective(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    fill = tuple(int(v) for v in np.asarray(img)[0, 0])
    img = img.rotate(rng.uniform(-18, 18), resample=Image.BICUBIC, fillcolor=fill)
    j = 0.08
    corners = [(0, 0), (W, 0), (W, H), (0, H)]
    dst = [(x + rng.uniform(-j, j) * W, y + rng.uniform(-j, j) * H) for x, y in corners]
    coeffs = _perspective_coeffs(corners, dst)
    return img.transform((W, H), Image.PERSPECTIVE, coeffs, Image.BICUBIC, fillcolor=fill)


def _occlude(
    img: Image.Image, rng: np.random.Generator, boxes: list[tuple[int, int, int, int]], n_black: int
) -> Image.Image:
    d = ImageDraw.Draw(img)
    k = int(rng.integers(1, 3))
    start = int(rng.integers(0, n_black - k + 1))
    x0 = boxes[start][0] - 4
    x1 = boxes[start + k - 1][2] + 4
    y0, y1 = boxes[start][1] - 6, boxes[start][3] + 6
    col = _rgb(rng, 60, 140) if rng.random() < 0.5 else (150, 110, 80)  # dirt / mud tone
    d.rounded_rectangle((x0, y0, x1, y1), radius=10, fill=col)
    return img.filter(ImageFilter.GaussianBlur(0.6))


def _crop_counter(
    img: Image.Image, rng: np.random.Generator, boxes: list[tuple[int, int, int, int]]
) -> Image.Image:
    """Cut the frame through the counter so at least 1.5 wheels are lost, then resize back."""
    if rng.random() < 0.5:  # cut on the left
        cut = int(boxes[1][0] + (boxes[1][2] - boxes[1][0]) * 0.5)
        crop = (cut, 0, W, H)
    else:  # cut on the right
        cut = int(boxes[-2][0] + (boxes[-2][2] - boxes[-2][0]) * 0.5)
        crop = (0, 0, cut, H)
    return img.crop(crop).resize((W, H), Image.BICUBIC)


def _not_a_meter(rng: np.random.Generator) -> tuple[Image.Image, str]:
    img = _background(rng)
    d = ImageDraw.Draw(img)
    kind = ["clock", "pressure_gauge", "scene"][int(rng.integers(0, 3))]
    cx, cy, r = W // 2, H // 2, int(rng.integers(150, 200))
    col = (20, 20, 20)
    if kind in ("clock", "pressure_gauge"):
        d.ellipse((cx - r - 12, cy - r - 12, cx + r + 12, cy + r + 12), fill=_rgb(rng, 60, 160))
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(240, 240, 235))
        font = _font(r // 6)
        if kind == "clock":
            for h in range(1, 13):
                a = h / 12 * 2 * math.pi
                d.text(
                    (cx + 0.8 * r * math.sin(a), cy - 0.8 * r * math.cos(a)),
                    str(h),
                    fill=col,
                    font=font,
                    anchor="mm",
                )
            for length, a in ((0.5, rng.uniform(0, 6.28)), (0.75, rng.uniform(0, 6.28))):
                d.line(
                    (cx, cy, cx + length * r * math.sin(a), cy - length * r * math.cos(a)),
                    fill=col,
                    width=6,
                )
        else:
            for i, v in enumerate(range(0, 11, 2)):
                a = math.radians(-135 + i * 54)
                d.text(
                    (cx + 0.75 * r * math.sin(a), cy - 0.75 * r * math.cos(a)),
                    str(v),
                    fill=col,
                    font=font,
                    anchor="mm",
                )
            a = math.radians(rng.uniform(-135, 135))
            d.line(
                (cx, cy, cx + 0.7 * r * math.sin(a), cy - 0.7 * r * math.cos(a)),
                fill=(200, 20, 20),
                width=5,
            )
            d.text((cx, cy + r * 0.45), "bar", fill=col, font=font, anchor="mm")
    else:
        for _ in range(int(rng.integers(5, 12))):
            x, y = int(rng.integers(0, W)), int(rng.integers(0, H))
            s = int(rng.integers(20, 120))
            shape = d.ellipse if rng.random() < 0.5 else d.rectangle
            shape((x, y, x + s, y + s), fill=_rgb(rng, 0, 255))
    return img, kind


def _render_bulk_meter(
    rng: np.random.Generator, black: str
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Woltman-style bulk meter: big housing with flange bolts, large dial, black wheels only."""
    # outdoor background: sand, concrete or painted steel
    base = [(196, 160, 112), (170, 168, 160), (120, 130, 110)][int(rng.integers(0, 3))]
    arr = np.array(base, np.float32)[None, None, :] + rng.normal(0, 14, (H, W, 1))
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img)
    cx, cy = W // 2 + int(rng.integers(-25, 25)), H // 2 + int(rng.integers(-15, 15))
    body = [(25, 60, 120), (30, 30, 35), (20, 85, 60), (110, 30, 30)][int(rng.integers(0, 4))]
    R = int(rng.integers(215, 232))
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=body)
    for k in range(8):  # flange bolts
        a = k / 8 * 2 * math.pi + 0.3
        bx, by = cx + (R - 16) * math.cos(a), cy + (R - 16) * math.sin(a)
        d.ellipse((bx - 9, by - 9, bx + 9, by + 9), fill=(150, 150, 150), outline=(60, 60, 60))
    r = R - 40
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_rgb(rng, 225, 250))
    n = len(black)
    cell_w = int(min(46, (2 * r - 80) / n))
    cell_h = int(cell_w * 1.45)
    gap = 3
    total_w = n * cell_w + (n - 1) * gap
    x0, y0 = cx - total_w // 2, cy - int(r * 0.42)
    d.rectangle((x0 - 8, y0 - 8, x0 + total_w + 8, y0 + cell_h + 8), fill=(20, 20, 20))
    for i, ch in enumerate(black):
        cell = _draw_wheel(
            cell_w, cell_h, int(ch), 0.0, (15, 15, 15), (245, 245, 240), int(cell_h * 0.72)
        )
        img.paste(cell, (x0 + i * (cell_w + gap), y0))
    small = _font(max(13, cell_h // 3))
    text_col = (40, 40, 40)
    d.text(
        (cx, cy - int(r * 0.78)), "WOLTMAN  DN100  Q3 100", fill=text_col, font=small, anchor="mm"
    )
    d.text((x0 + total_w + 14, y0 + cell_h // 2), "m", fill=text_col, font=small, anchor="lm")
    for k, label in enumerate(("x0.1", "x0.01", "x0.001", "x0.0001")):  # red pointer dials
        dx = cx - int(r * 0.54) + k * int(r * 0.36)
        dy = cy + int(r * 0.28)
        dr = int(r * 0.13)
        d.ellipse((dx - dr, dy - dr, dx + dr, dy + dr), outline=text_col, width=2)
        a = rng.uniform(0, 2 * math.pi)
        d.line((dx, dy, dx + dr * math.sin(a), dy - dr * math.cos(a)), fill=(200, 20, 20), width=3)
        d.text((dx, dy + dr + 10), label, fill=text_col, font=_font(12), anchor="mm")
    serial = "".join(str(int(v)) for v in rng.integers(0, 10, size=9))
    d.text((cx, cy + int(r * 0.7)), f"S/N {serial}", fill=text_col, font=small, anchor="mm")
    return img, (x0, y0, x0 + total_w, y0 + cell_h)


def _dust(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    """Thin brown dust film plus specks over the whole face."""
    arr = np.asarray(img, np.float32)
    film = np.array([170, 140, 100], np.float32)
    alpha = rng.uniform(0.15, 0.3)
    low = rng.normal(0, 1, (H // 16, W // 16))
    mask = (
        np.asarray(
            Image.fromarray(((low - low.min()) / np.ptp(low) * 255).astype(np.uint8)).resize(
                (W, H), Image.BICUBIC
            ),
            np.float32,
        )[..., None]
        / 255
    )
    arr = arr * (1 - alpha * mask) + film * alpha * mask
    specks = rng.random((H, W)) < 0.004
    arr[specks] = arr[specks] * 0.4 + film * 0.6
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _sun_glare(
    img: Image.Image, rng: np.random.Generator, box: tuple[int, int, int, int]
) -> Image.Image:
    """Harsh direct sun: whole image over-exposed, plus a hotspot on the counter window edge.

    The hotspot overlaps the top or bottom of the wheels at 50-65 % strength, so the digits
    are washed out but still legible.
    """
    x0, y0, x1, y1 = box
    arr = np.asarray(img, np.float32) / 255
    arr = arr ** rng.uniform(0.6, 0.75) * 255  # over-exposure
    gx = rng.uniform(x0 + 0.2 * (x1 - x0), x1 - 0.2 * (x1 - x0))
    gy = y0 + rng.uniform(-6, 6) if rng.random() < 0.5 else y1 + rng.uniform(-6, 6)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    mask = np.exp(
        -(((xx - gx) / rng.uniform(70, 120)) ** 2 + ((yy - gy) / rng.uniform(14, 22)) ** 2)
    )
    strength = rng.uniform(0.5, 0.65)
    arr = arr * (1 - strength * mask[..., None]) + 255 * strength * mask[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _sand(
    img: Image.Image, rng: np.random.Generator, box: tuple[int, int, int, int]
) -> Image.Image:
    """Sand grains settled on the glass, mostly along the lower edge of the counter window."""
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    for _ in range(int(rng.integers(150, 300))):
        x = rng.uniform(x0 - 40, x1 + 40)
        y = y1 + 4 + abs(rng.normal(0, 18)) if rng.random() < 0.8 else rng.uniform(0, H)
        s = rng.uniform(0.8, 2.2)
        c = tuple(int(v) for v in rng.integers([180, 140, 90], [230, 190, 140]))
        d.ellipse((x - s, y - s, x + s, y + s), fill=c)
    return img


def _farm_bulk(rng: np.random.Generator) -> Sample:
    n = int(rng.integers(6, 9))
    digits = rng.integers(0, 10, size=n)
    digits[0] = 0 if rng.random() < 0.6 else digits[0]
    black = "".join(str(v) for v in digits)
    img, box = _render_bulk_meter(rng, black)
    effects = [e for e in ("dust", "sun_glare", "sand") if rng.random() < 0.6] or ["dust"]
    if "dust" in effects:
        img = _dust(img, rng)
    if "sun_glare" in effects:
        img = _sun_glare(img, rng, box)
    if "sand" in effects:
        img = _sand(img, rng, box)
    tags = ["farm_bulk", *effects, f"digits_{n}"]
    return Sample(img, str(int(black)), black, tags, False, False)


def make_sample(seed: int, index: int, condition: str) -> Sample:
    rng = np.random.default_rng([seed, index])
    if condition == "not_a_meter":
        img, kind = _not_a_meter(rng)
        return Sample(img, "", "", ["not_a_meter", kind], True, True)
    if condition == "farm_bulk":
        return _farm_bulk(rng)

    n_total = int(rng.integers(5, 9))
    n_red = int(rng.integers(0, min(3, n_total - 4) + 1))
    n_black = n_total - n_red
    digits = rng.integers(0, 10, size=n_total)
    digits[0] = 0 if rng.random() < 0.7 else digits[0]  # leading zeros are common
    roll = 0.0
    tags = [condition]
    if condition == "rolling":
        digits[-1] = int(rng.integers(0, 9))  # 0..8, so no carry into the next wheel
        roll = float(rng.uniform(0.3, 0.7))
        tags.append("rolling_digit")
    black = "".join(str(v) for v in digits[:n_black])
    red = "".join(str(v) for v in digits[n_black:])
    raw = black + (("." + red) if red else "")
    reading = str(int(black)) + (("." + red) if red else "")

    img, boxes = _render_meter(rng, black, red, roll)
    counter_box = (boxes[0][0], boxes[0][1], boxes[-1][2], boxes[-1][3])
    if condition == "glare":
        img = _glare(img, rng, counter_box)
    elif condition == "blur":
        img = _motion_blur(img, rng)
    elif condition == "low_light":
        img = _low_light(img, rng)
    elif condition == "rotation_perspective":
        img = _rotate_perspective(img, rng)
    elif condition == "occluded":
        img = _occlude(img, rng, boxes, n_black)
    elif condition == "cropped":
        img = _crop_counter(img, rng, boxes)
    tags.append(f"digits_{n_total}")
    if red:
        tags.append("red_decimals")

    retake = condition in RETAKE_CONDITIONS
    return Sample(img, "" if retake else reading, raw, tags, retake, False)


def generate(out_dir: Path, per_condition: int, seed: int) -> list[dict[str, str]]:
    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, str]] = []
    index = 0
    for condition in CONDITIONS:
        for k in range(per_condition):
            s = make_sample(seed, index, condition)
            name = f"syn_{index:04d}_{condition}_{k:02d}.png"
            s.image.save(img_dir / name, format="PNG", optimize=False)
            rows.append(
                {
                    "filename": name,
                    "true_reading": s.true_reading,
                    "raw_digits": s.raw_digits,
                    "expected_needs_retake": str(s.expected_retake).lower(),
                    "expected_not_a_meter": str(s.expected_not_a_meter).lower(),
                    "condition_tags": ";".join(s.tags),
                }
            )
            index += 1
    with open(out_dir / "labels.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LABEL_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", type=Path, default=Path("data/synthetic"))
    p.add_argument("--per-condition", type=int, default=30)
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args(argv)
    rows = generate(args.out, args.per_condition, args.seed)
    print(f"Wrote {len(rows)} images and labels.csv to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
