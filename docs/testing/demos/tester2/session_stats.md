# Session statistics

| Tester | Lang | Started (UAE) | Farm | Msgs in/out | Photos | Read OK | Accepted | Simulated days | EC values | Retakes | Corrected | Guard failures | LLM/template replies | Errors | Avg reply | Median reply | Median photo reply |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tester 2 | en | 2026-12-14 04:24 | own farm | 18/20 | 4 | 1 | 1 | 1 | 1 | 3 | 1 | 0 | 2/0 | 0 | 2.1 s | 1.4 s | 4.7 s |

- *Read OK*: photos the reader read and validation passed (first readings still waiting for YES included).
- *Accepted*: readings confirmed with YES, plus later photos accepted directly.
- *Corrected*: retake requests followed by a successful read of the next photo.
- *Guard failures*: generated replies the number-grounding guard rejected (the template was sent instead).
- Latency: from receiving a message to handing the first reply to Twilio or Telegram.
