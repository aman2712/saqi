"""Download a WhatsApp photo from Twilio, strip its metadata, and always delete it afterwards.

Twilio media URLs need HTTP Basic auth (account SID + auth token) and redirect to a storage
host; httpx drops the Authorization header on a cross-origin redirect, so the credentials
are only sent to Twilio. The downloaded bytes are re-encoded from pixels only (no EXIF/GPS)
into a temporary PNG, the original bytes are discarded, and `downloaded_image()` deletes the
file when the block exits, even on errors.
"""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

IMAGE_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp", "image/heic", "image/heif"}
AUDIO_PREFIX = "audio/"


class MediaError(RuntimeError):
    """The photo could not be downloaded or is not a usable image."""


def fetch_bytes(url: str, auth: tuple[str, str] | None, max_bytes: int,
                timeout_s: float = 20.0, client: httpx.Client | None = None) -> bytes:
    own = client is None
    http = client or httpx.Client(timeout=timeout_s, follow_redirects=True)
    try:
        with http.stream("GET", url, auth=auth) as resp:
            if resp.status_code != 200:
                raise MediaError(f"media download failed with HTTP {resp.status_code}")
            chunks, size = [], 0
            for chunk in resp.iter_bytes():
                size += len(chunk)
                if size > max_bytes:
                    raise MediaError(f"media larger than {max_bytes} bytes")
                chunks.append(chunk)
            return b"".join(chunks)
    except httpx.HTTPError as e:
        raise MediaError(f"media download failed: {e.__class__.__name__}") from e
    finally:
        if own:
            http.close()


def strip_to_png(data: bytes) -> bytes:
    """Pixels only: apply EXIF orientation, drop every metadata block, encode as PNG."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            clean = Image.new("RGB", im.size)
            clean.paste(im)
    except (UnidentifiedImageError, OSError) as e:
        raise MediaError("not a readable image") from e
    buf = io.BytesIO()
    clean.save(buf, format="PNG")
    return buf.getvalue()


@contextlib.contextmanager
def temporary_png(data: bytes) -> Iterator[Path]:
    """Yield a temporary, metadata-free PNG of the photo; delete it when the block exits."""
    png = strip_to_png(data)
    fd, name = tempfile.mkstemp(prefix="saqi_", suffix=".png")
    path = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(png)
        yield path
    finally:
        with contextlib.suppress(FileNotFoundError):
            path.unlink()


@contextlib.contextmanager
def downloaded_image(url: str, auth: tuple[str, str] | None, max_bytes: int,
                     client: httpx.Client | None = None) -> Iterator[Path]:
    """Download a photo, then as `temporary_png`."""
    with temporary_png(fetch_bytes(url, auth, max_bytes, client=client)) as path:
        yield path
