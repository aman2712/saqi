"""Rehearse the bot without a phone: send texts, photos and location pins to the webhook.

Start the server in log mode (replies are kept in memory instead of going to Twilio):

    SAQI_SEND_MODE=log TUNNEL=none scripts/run_bot.sh

Then, in another terminal:

    uv run python scripts/fake_whatsapp.py                       # interactive
    uv run python scripts/fake_whatsapp.py --script demo         # the full DEMO flow
    uv run python scripts/fake_whatsapp.py --script demo --lang ar

Interactive commands: plain text is sent as a message;
    /photo PATH        send an image (served to the bot from a temporary local web server)
    /loc LAT LON       share a location pin
    /voice             send a (fake) voice note
    /sample            send the bot's own sample meter photo back to it
    /quit

Requests are signed with TWILIO_AUTH_TOKEN from .env, so signature checking stays on.
The fake phone number is never stored by the bot (only its salted hash).
"""

from __future__ import annotations

import argparse
import contextlib
import http.server
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from saqi.env import load_dotenv  # noqa: E402

SCRIPTS = {
    "demo": {
        "en": ["Hi", "1", "DEMO", "/photo {meter}", "YES", "SIMULATE 41", "EC 7.2",
               "/photo {bad}", "STATUS", "DELETE"],
        "ar": ["مرحبا", "تجربة", "/photo {meter}", "نعم", "محاكاة 41", "EC 7.2",
               "/photo {bad}", "الحالة", "حذف"],
        "hi": ["नमस्ते", "DEMO", "/photo {meter}", "हाँ", "SIMULATE 41", "EC 7.2",
               "/photo {bad}", "STATUS", "हटाओ"],
    },
    "setup": {
        "en": ["Hi", "1", "SETUP", "200 date palms", "drip", "my pump gives 15 m3 an hour",
               "/loc 23.14 53.80", "/photo {meter}", "YES", "SIMULATE 45", "DELETE"],
    },
}


class MediaServer:
    """Serves files at random URLs on 127.0.0.1 so the bot can download them like Twilio media."""

    def __init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="saqi_fake_media_"))
        handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(  # noqa: E731
            *a, directory=str(self.dir), **k)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.RequestHandlerClass.log_message = lambda *a, **k: None  # type: ignore
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url_for(self, path: Path) -> str:
        name = f"{secrets.token_hex(8)}{path.suffix.lower() or '.jpg'}"
        shutil.copy(path, self.dir / name)
        return f"http://127.0.0.1:{self.httpd.server_port}/{name}"

    def close(self) -> None:
        self.httpd.shutdown()
        shutil.rmtree(self.dir, ignore_errors=True)


def content_type(path: Path) -> str:
    return {".png": "image/png", ".webp": "image/webp"}.get(path.suffix.lower(), "image/jpeg")


class FakePhone:
    def __init__(self, base: str, phone: str, token: str, timeout: float) -> None:
        self.base = base.rstrip("/")
        self.phone = phone
        self.token = token
        self.timeout = timeout
        self.http = httpx.Client(timeout=30)
        self.media = MediaServer()
        self.seq = self.http.get(f"{self.base}/dev/outbox", params={"phone": phone}).json()["next"]

    def post(self, params: dict[str, str]) -> list[dict]:
        params = {"From": self.phone, "To": "whatsapp:+14155238886",
                  "MessageSid": "SM" + secrets.token_hex(16), "NumMedia": "0", "Body": ""} | params
        url = f"{self.base}/twilio/whatsapp"
        headers = {}
        if self.token:
            from twilio.request_validator import RequestValidator

            headers["X-Twilio-Signature"] = RequestValidator(self.token).compute_signature(
                url, params)
        started = time.time()
        r = self.http.post(url, data=params, headers=headers)
        if r.status_code != 200:
            print(f"  !! webhook answered HTTP {r.status_code}: {r.text[:200]}")
            return []
        replies: list[dict] = []
        deadline = started + self.timeout
        while time.time() < deadline:
            time.sleep(0.3)
            data = self.http.get(f"{self.base}/dev/outbox",
                                 params={"phone": self.phone, "since": self.seq}).json()
            if data["replies"]:
                replies += data["replies"]
                self.seq = data["replies"][-1]["seq"] + 1
            if not data["busy"] and replies:
                break
            if not data["busy"] and time.time() - started > 2:
                break
        for m in replies:
            print(f"  ⟵ [{m['ts'] - started:5.1f}s] " + m["text"].replace("\n", "\n             "))
            if m.get("media_url"):
                print(f"             (media: {m['media_url']})")
                self.last_media = m["media_url"]
        if not replies:
            print("  (no reply)")
        return replies

    def handle(self, line: str) -> bool:
        line = line.strip()
        if not line:
            return True
        print(f"⟶ {line}")
        if line == "/quit":
            return False
        if line.startswith("/photo "):
            path = Path(line.split(" ", 1)[1]).expanduser()
            if not path.exists():
                print(f"  !! no such file: {path}")
                return True
            self.post({"NumMedia": "1", "MediaUrl0": self.media.url_for(path),
                       "MediaContentType0": content_type(path)})
        elif line == "/sample":
            url = getattr(self, "last_media", None) or f"{self.base}/samples/meter.png"
            self.post({"NumMedia": "1", "MediaUrl0": url, "MediaContentType0": "image/png"})
        elif line.startswith("/loc "):
            _, lat, lon = line.split()
            self.post({"Latitude": lat, "Longitude": lon})
        elif line == "/voice":
            self.post({"NumMedia": "1", "MediaUrl0": "http://127.0.0.1:9/none.ogg",
                       "MediaContentType0": "audio/ogg"})
        else:
            self.post({"Body": line})
        return True


def default_images() -> dict[str, str]:
    """A synthetic farm-bulk meter and a not-a-meter image (written to a temp folder)."""
    from eval.synthetic.generate import make_sample

    out = Path(tempfile.mkdtemp(prefix="saqi_fake_imgs_"))
    meter, bad = out / "farm_bulk.png", out / "not_a_meter.png"
    make_sample(42, 0, "farm_bulk").image.save(meter)
    make_sample(42, 3, "not_a_meter").image.save(bad)
    return {"meter": str(meter), "bad": str(bad)}


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--url", default=os.environ.get("FAKE_WHATSAPP_URL", "http://127.0.0.1:8000"))
    p.add_argument("--phone", default="whatsapp:+10000000001", help="fake sender number")
    p.add_argument("--script", choices=sorted(SCRIPTS), help="run a scripted conversation")
    p.add_argument("--lang", default="en", choices=["en", "ar", "hi"])
    p.add_argument("--meter", help="meter photo for the script (default: synthetic farm_bulk)")
    p.add_argument("--timeout", type=float, default=45.0, help="seconds to wait for replies")
    p.add_argument("--no-sign", action="store_true", help="do not sign requests")
    args = p.parse_args(argv)

    token = "" if args.no_sign else os.environ.get("TWILIO_AUTH_TOKEN", "")
    try:
        phone = FakePhone(args.url, args.phone, token, args.timeout)
    except httpx.HTTPError as e:
        print(f"Cannot reach {args.url}/dev/outbox ({e}). Is the server running with "
              "SAQI_SEND_MODE=log?", file=sys.stderr)
        return 1
    try:
        if args.script:
            steps = SCRIPTS[args.script].get(args.lang) or SCRIPTS[args.script]["en"]
            images = default_images()
            if args.meter:
                images["meter"] = args.meter
            for step in steps:
                phone.handle(step.format(**images))
            return 0
        print("Type messages. /photo PATH, /loc LAT LON, /voice, /sample, /quit")
        with contextlib.suppress(EOFError, KeyboardInterrupt):
            while phone.handle(input("> ")):
                pass
        return 0
    finally:
        phone.media.close()


if __name__ == "__main__":
    raise SystemExit(main())
