"""Entry point of the web chat on Vercel (`[tool.vercel]` in pyproject.toml, docs/web_chat.md).

Locally: uv run uvicorn saqi.bot.vercel_app:app --port 8010
"""

import os

if os.environ.get("VERCEL"):  # only /tmp is writable there
    os.environ.setdefault("SAQI_CACHE_DIR", "/tmp/saqi")

from saqi.bot.web import create_web_app  # noqa: E402

app = create_web_app()
