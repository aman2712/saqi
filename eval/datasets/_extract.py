"""Safe zip extraction shared by the download scripts."""

from __future__ import annotations

import zipfile
from collections.abc import Callable
from pathlib import Path


def safe_extract(zip_path: Path, dest: Path, keep: Callable[[str], bool]) -> int:
    """Extract members for which keep(name) is True. Refuses paths that escape `dest`."""
    dest = dest.resolve()
    count = 0
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir() or not keep(info.filename):
                continue
            target = (dest / info.filename).resolve()
            if not target.is_relative_to(dest):
                raise ValueError(f"Unsafe path in archive: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                while chunk := src.read(1 << 20):
                    out.write(chunk)
            count += 1
    return count
