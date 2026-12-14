# Session statistics

| Tester | Lang | Started (UAE) | Farm | Msgs in/out | Photos | Read OK | Accepted | Simulated days | EC values | Retakes | Corrected | Guard failures | LLM/template replies | Errors | Avg reply | Median reply | Median photo reply |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SR1 | en | 2026-12-14 04:36 | own farm | 10/12 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 1/0 | 0 | 1.5 s | 0.6 s | 6.5 s |

- *Read OK*: photos the reader read and validation passed (first readings still waiting for YES included).
- *Accepted*: readings confirmed with YES, plus later photos accepted directly.
- *Corrected*: retake requests followed by a successful read of the next photo.
- *Guard failures*: generated replies the number-grounding guard rejected (the template was sent instead).
- Latency: from receiving a message to handing the first reply to Twilio or Telegram.
