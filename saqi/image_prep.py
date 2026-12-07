"""Prepare a photo before it leaves the machine: strip all metadata and resize.

The output is a fresh JPEG built from pixel data only, so EXIF (including GPS), XMP, ICC and
maker notes are dropped. Orientation from EXIF is applied to the pixels first.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

from PIL import Image, ImageOps

MAX_LONG_SIDE = 1568  # larger images are downscaled by the API anyway
MIN_LONG_SIDE = 600  # tiny crops (e.g. 200x60 px) are upscaled so digits stay legible


def prepare_image(path: str | Path) -> bytes:
    """Return metadata-free JPEG bytes, resized to MIN_LONG_SIDE..MAX_LONG_SIDE on the long side."""
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
        long_side = max(im.size)
        if long_side > MAX_LONG_SIDE or long_side < MIN_LONG_SIDE:
            target = MAX_LONG_SIDE if long_side > MAX_LONG_SIDE else MIN_LONG_SIDE
            scale = target / long_side
            new_size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
            im = im.resize(new_size, Image.LANCZOS)
        clean = Image.new("RGB", im.size)
        clean.paste(im)
        buf = io.BytesIO()
        clean.save(buf, format="JPEG", quality=90)  # no exif= argument: nothing is written
        return buf.getvalue()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
