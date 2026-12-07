"""Download the Hangzhou word-wheel water meter dataset (Dryad) into data/hangzhou/.

    python eval/datasets/download_hangzhou.py

Dryad only allows file downloads with an API token. It returned 401 without one and 403 to
scripted web downloads when tested on 2026-12-07. Options:
  - Set DRYAD_API_TOKEN (a bearer token), or DRYAD_CLIENT_ID and DRYAD_CLIENT_SECRET
    (Dryad API account), in the environment or .env. The script then downloads the
    2.6 GB archive and extracts only the 5-digit recognition test split.
  - Or download by hand (instructions are printed).
The dataset is released under CC0 1.0 on Dryad. We still keep it out of the repo (size, and
the hackathon rule to not copy third-party datasets).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from eval.datasets._extract import safe_extract  # noqa: E402
from saqi.env import load_dotenv  # noqa: E402

DOI = "10.5061/dryad.7d7wm3860"
API = "https://datadryad.org/api/v2"
ARCHIVE_FILE_ID = 5091998  # Word-Wheel_Water_Meter_Dataset.zip, version 9 (2.61 GB)
ZIP_NAME = "Word-Wheel_Water_Meter_Dataset.zip"
DEST = Path("data/hangzhou")

MANUAL = f"""
Automatic download is not possible without a Dryad API token. Download manually:
  1. Open https://doi.org/{DOI} in a browser.
  2. Download "{ZIP_NAME}" (2.61 GB).
  3. Move it to {DEST / "raw" / ZIP_NAME} and run this script again. Only the 5-digit
     recognition test split is extracted.
  4. Check the label format: python eval/datasets/hangzhou.py --inspect
"""


def _token() -> str | None:
    if tok := os.environ.get("DRYAD_API_TOKEN"):
        return tok
    cid, secret = os.environ.get("DRYAD_CLIENT_ID"), os.environ.get("DRYAD_CLIENT_SECRET")
    if cid and secret:
        r = httpx.post(
            "https://datadryad.org/oauth/token",
            data={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret},
            timeout=30,
        )
        r.raise_for_status()
        return r.json()["access_token"]
    return None


def _download(token: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    url = f"{API}/files/{ARCHIVE_FILE_ID}/download"
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r{done / 1e9:.2f} / {total / 1e9:.2f} GB", end="", flush=True)
    print()
    tmp.rename(target)


def _keep(name: str) -> bool:
    low = name.lower()
    return "recogn" in low and "5" in low and "/test/" in low


def main() -> int:
    load_dotenv()
    zip_path = DEST / "raw" / ZIP_NAME
    if not zip_path.is_file():
        token = _token()
        if token is None:
            print(MANUAL)
            return 1
        try:
            _download(token, zip_path)
        except httpx.HTTPError as e:
            print(f"Download failed: {e}" + MANUAL)
            return 1
    n = safe_extract(zip_path, DEST, keep=_keep)
    print(f"Extracted {n} files (5-digit recognition test split) under {DEST}")
    print("Now check the label format: python eval/datasets/hangzhou.py --inspect")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
