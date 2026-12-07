"""Download the Toloka Water Meters dataset from Kaggle into data/toloka/ (gitignored).

    python eval/datasets/download_toloka.py

Uses the Kaggle CLI if credentials exist (~/.kaggle/kaggle.json, ~/.kaggle/access_token, or
the KAGGLE_API_TOKEN / KAGGLE_USERNAME+KAGGLE_KEY environment variables, also read from .env).
Otherwise prints manual instructions. Licence: CC BY-NC-ND 4.0, so do not commit the data.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from eval.datasets._extract import safe_extract  # noqa: E402
from saqi.env import load_dotenv  # noqa: E402

SLUG = "tapakah68/yandextoloka-water-meters-dataset"
DEST = Path("data/toloka")
ZIP_NAME = "yandextoloka-water-meters-dataset.zip"

MANUAL = f"""
Kaggle credentials not found. Download manually:
  1. Sign in at https://www.kaggle.com and open
     https://www.kaggle.com/datasets/{SLUG}
  2. Click "Download" and save {ZIP_NAME}
  3. Put the zip in {DEST / "raw"}/ and run this script again (it will extract it), or
     unzip it so that {DEST}/WaterMeters/images/ and {DEST}/WaterMeters/data.csv exist.
Or set up the Kaggle API: https://www.kaggle.com/docs/api (Account -> Create New Token).
"""


def has_credentials() -> bool:
    home = Path.home() / ".kaggle"
    return (
        (home / "kaggle.json").is_file()
        or (home / "access_token").is_file()
        or bool(os.environ.get("KAGGLE_API_TOKEN"))
        or bool(os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY"))
    )


def extract(zip_path: Path) -> None:
    n = safe_extract(
        zip_path,
        DEST,
        keep=lambda name: name.startswith("WaterMeters/images/") or name == "WaterMeters/data.csv",
    )
    print(f"Extracted {n} files to {DEST / 'WaterMeters'}")


def main() -> int:
    load_dotenv()
    raw = DEST / "raw"
    zip_path = raw / ZIP_NAME
    if not zip_path.is_file():
        if not has_credentials():
            print(MANUAL)
            return 1
        kaggle = shutil.which("kaggle")
        cmd = [kaggle] if kaggle else [sys.executable, "-m", "kaggle.cli"]
        raw.mkdir(parents=True, exist_ok=True)
        result = subprocess.run([*cmd, "datasets", "download", SLUG, "-p", str(raw)], check=False)
        if result.returncode != 0 or not zip_path.is_file():
            print("Kaggle download failed." + MANUAL)
            return 1
    extract(zip_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
