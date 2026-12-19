# Live chat on the website

`site/live.html` is a chat pane for the real bot. The page is on GitHub Pages; the bot
(`saqi/bot/web.py`) runs on Vercel. It needs no database: the server returns the conversation
state to the browser as a signed token, and the browser sends it back with the next message.

## Set it up

Vercel's free Hobby plan is enough. It is for non-commercial use.

1. **API key.** In the Anthropic console, make a separate key for the website in a workspace with
   its own spend limit. The public page then can't use up the testers' budget.
2. **Vercel project.** Import the GitHub repo at vercel.com/new. Leave the root directory as it
   is. `pyproject.toml` names the entry point and `.vercelignore` leaves out everything except
   the bot. Add two environment variables:
   - `ANTHROPIC_API_KEY`: the key from step 1
   - `SAQI_PHONE_SALT`: a new random value, from
     `python -c "import secrets; print(secrets.token_hex(32))"`. It signs the state token.
     Changing it ends every open chat.
3. **Check it.** Open `https://YOUR-PROJECT.vercel.app/health`. It should show `{"ok":true}`.
4. **Firewall rule.** In the project's Firewall tab, add a rate-limit rule for the path `/chat`,
   counted by IP, for example 30 requests per 60 seconds. Hobby includes one such rule.
5. **Connect the website.** In the GitHub repo, go to Settings > Secrets and variables >
   Actions > Variables. Add `SAQI_CHAT_API` with the production address, without a final slash.
   Then run the Pages workflow again.

Until step 5 is done, the page says the bot is offline and links to the replay. To switch the chat
off later, delete the variable and run the Pages workflow again, then pause the Vercel project.

If the site moves to another domain, set `SAQI_WEB_ORIGINS` on Vercel.

## Limits

| Limit | Value | Where |
|---|---|---|
| Messages per address | 15 a minute, 120 a day | `RateLimiter` in `saqi/bot/web.py` |
| Messages per server process | 1,500 a day | same |
| Photo | 4 MB, 25 megapixels (the page shrinks photos first) | `check_photo` |
| Text | 500 characters | `MAX_TEXT` |
| Allowed sites | `https://aman2712.github.io` | `SAQI_WEB_ORIGINS` |

The message limits are counted in memory. Vercel can run several processes and restarts them
often, so these limits slow abuse down but don't stop it. The origin check doesn't stop scripts,
which can send any origin. The firewall rule and the spend limit on the key are the firm limits.
When the key reaches its limit, photos get an apology and typed commands still work.

## Run it locally

```bash
SAQI_WEB_ORIGINS=http://localhost:8011 uv run uvicorn saqi.bot.vercel_app:app --port 8010
SAQI_CHAT_API=http://localhost:8010 uv run python scripts/build_site.py --repo aman2712/saqi
python3 -m http.server 8011 -d site     # then open http://localhost:8011/live.html
```

Afterwards run `build_site.py` again without `SAQI_CHAT_API`, so the local address isn't committed.
