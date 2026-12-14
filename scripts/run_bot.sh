#!/usr/bin/env bash
# Start Saqi's WhatsApp bot locally behind a public tunnel and print the Twilio webhook URL.
#
#   scripts/run_bot.sh                 # cloudflared if installed, else ngrok
#   TUNNEL=ngrok scripts/run_bot.sh    # force ngrok (set NGROK_DOMAIN for a fixed free domain)
#   TUNNEL=none scripts/run_bot.sh     # no tunnel (local rehearsal with scripts/fake_whatsapp.py)
#   PORT=8000                          # local port (default 8000)
#
# Needs a filled-in .env (see .env.example). Stop with Ctrl-C: the tunnel stops with it.
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${PORT:-8000}"
TUNNEL="${TUNNEL:-auto}"
LOG_DIR=".cache/saqi"
mkdir -p "$LOG_DIR"
TUNNEL_LOG="$LOG_DIR/tunnel.log"
TUNNEL_PID=""

cleanup() {
  if [[ -n "$TUNNEL_PID" ]] && kill -0 "$TUNNEL_PID" 2>/dev/null; then
    kill "$TUNNEL_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

if [[ "$TUNNEL" == "auto" ]]; then
  if command -v cloudflared >/dev/null 2>&1; then TUNNEL=cloudflared
  elif command -v ngrok >/dev/null 2>&1; then TUNNEL=ngrok
  else
    echo "No tunnel found. Install one:  brew install cloudflared   (or ngrok)" >&2
    exit 1
  fi
fi

PUBLIC_URL=""
case "$TUNNEL" in
  cloudflared)
    : > "$TUNNEL_LOG"
    cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:${PORT}" >"$TUNNEL_LOG" 2>&1 &
    TUNNEL_PID=$!
    for _ in $(seq 1 60); do
      PUBLIC_URL="$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' "$TUNNEL_LOG" | head -1 || true)"
      [[ -n "$PUBLIC_URL" ]] && break
      sleep 0.5
    done
    ;;
  ngrok)
    if [[ -n "${NGROK_DOMAIN:-}" ]]; then
      ngrok http "$PORT" --domain "$NGROK_DOMAIN" --log stdout >"$TUNNEL_LOG" 2>&1 &
    else
      ngrok http "$PORT" --log stdout >"$TUNNEL_LOG" 2>&1 &
    fi
    TUNNEL_PID=$!
    for _ in $(seq 1 60); do
      PUBLIC_URL="$(curl -s http://127.0.0.1:4040/api/tunnels 2>/dev/null \
        | grep -Eo '"public_url":"https://[^"]+"' | head -1 | cut -d'"' -f4 || true)"
      [[ -n "$PUBLIC_URL" ]] && break
      sleep 0.5
    done
    ;;
  none)
    PUBLIC_URL="http://127.0.0.1:${PORT}"
    ;;
  *)
    echo "Unknown TUNNEL=$TUNNEL (use cloudflared, ngrok or none)" >&2
    exit 1
    ;;
esac

if [[ -z "$PUBLIC_URL" ]]; then
  echo "The tunnel did not report a public URL. See $TUNNEL_LOG" >&2
  exit 1
fi
export PUBLIC_BASE_URL="$PUBLIC_URL"

echo "== Preflight =="
if ! uv run python -m saqi.bot.settings --check; then
  echo "Fix the problems above (in .env), then run this script again." >&2
  exit 1
fi

cat <<EOF

================================================================================
  Webhook URL (paste into Twilio, "When a message comes in", method POST):

      ${PUBLIC_URL}/twilio/whatsapp

  Twilio Console > Messaging > Try it out > Send a WhatsApp message >
  Sandbox settings.  This URL changes every time you restart with a quick
  cloudflared tunnel: paste it again after each restart.
================================================================================

EOF

uv run uvicorn saqi.bot.app:app --host 127.0.0.1 --port "$PORT" --proxy-headers \
  --forwarded-allow-ips '*'
