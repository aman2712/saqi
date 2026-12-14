# Milestone 3: testing with real people

On 14 Dec 2026 two people used the live Saqi bot on Telegram: Tester 2, on their own account,
and SR1, a farmer, in an assisted session. Saqi is designed for WhatsApp; the Twilio trial
account could not be upgraded and limits testing to one verified number at a time, so Telegram
stood in, running the same conversation, reader, engine and guard.

| File | What it holds |
|---|---|
| [demos/TESTING_REPORT.md](demos/TESTING_REPORT.md) | Summary, numbers, findings and what was fixed |
| [demos/TESTER_2_REPORT.md](demos/TESTER_2_REPORT.md) | Tester 2's session, step by step |
| [demos/SR1_REPORT.md](demos/SR1_REPORT.md) | SR1's assisted session, step by step |

Transcripts and per-session numbers are in `demos/tester2/` and `demos/sr1/`. To export them
from the bot's database (before a tester sends DELETE):

```bash
uv run python scripts/session_stats.py                      # find farm ids
uv run python scripts/session_stats.py --farms <ids> --out <file.md>
uv run python scripts/export_transcripts.py --farms <ids>   # docs/testing/transcripts/
```
