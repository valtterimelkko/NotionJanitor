# Observability

How to see what Notion Janitor is doing, confirm it is healthy, and diagnose it when it goes silent. **Read this first when investigating "the janitor hasn't asked me about notes in a while".**

The single most important fact: a totally broken scan looks identical to "nothing to review" from the user's side (no Telegram messages either way). The features below exist specifically to make that case visible.

---

## Where logs live

There are two parallel sinks, both written from the same root logger:

1. **journald** (primary) — captured automatically by the systemd unit:
   ```bash
   journalctl -u notion-janitor -n 200
   journalctl -u notion-janitor --since "1 hour ago"
   journalctl -u notion-janitor -f
   ```

2. **Rotated file** — `LOG_FILE` (default `/var/log/notion-janitor/notion-janitor.log`), rolling over at 5 MiB with 5 backups:
   ```bash
   tail -n 200 /var/log/notion-janitor/notion-janitor.log
   grep -E "ERROR|API error" /var/log/notion-janitor/notion-janitor.log
   ```

Vendor HTTP libraries are pinned to `WARNING` so tokens and request URLs do not leak into either sink. Z.AI request bodies and note content are not logged by the summariser.

---

## Manual and scheduled execution

To exercise the complete pipeline outside Monday, export the environment and run a live one-shot scan:

```bash
cd /opt/notionjanitor
set -a; source /etc/notion-janitor/notion-janitor.env; set +a
timeout --foreground 900 .venv/bin/python main.py --run-once
```

This sends real Telegram review messages, creates pending-review state, and records a non-dry scan run. Use `--dry-run` instead when checking connectivity without sending or mutating anything. The systemd service loads the same file through `EnvironmentFile=`.

The normal weekly process is APScheduler inside `notion-janitor.service`; it no longer depends on Pi Web UI. Confirm that the service is enabled and that its startup log reports the next Monday run:

```bash
systemctl is-enabled notion-janitor.service
systemctl status notion-janitor.service
journalctl -u notion-janitor.service | grep -E "Scheduler active|Weekly scan complete"
```

---

## The per-scan summary

Every scan ends by logging one structured line:

```
Weekly scan complete: {'scanned': 23, 'scanned_linked': 13, 'scanned_orphans': 10, 'sent': 23, 'errors': 0, 'cleared_stale': 0}
```

| field | meaning |
|---|---|
| `scanned` | total candidate notes found across both sub-queries |
| `scanned_linked` | stale notes with a Project relation (capped at `STALE_NOTE_LIMIT`) |
| `scanned_orphans` | stale notes with **no** Project relation (capped separately) |
| `sent` | Telegram review messages actually sent |
| `errors` | notes that failed to process (summarise/send) |
| `cleared_stale` | old pending reviews auto-removed before scanning |

`sent: 0` with `errors > 0` means an upstream outage. `sent: 0` with `errors: 0` is benign (all candidates already pending, or genuinely nothing stale).

---

## Scan-run history

Each run is persisted in `scan_runs` in the SQLite state DB (`STATE_DB_PATH`, normally `/var/lib/notion-janitor/janitor.db` under systemd):

```bash
sqlite3 /var/lib/notion-janitor/janitor.db \
  "SELECT id, started_at, duration_s, scanned, sent, errors, dry_run
   FROM scan_runs ORDER BY id DESC LIMIT 10;"
```

`StateStore.last_successful_scan()` returns the most recent non-dry run that sent at least one message. It is logged at startup. If that timestamp is stale while scans keep running, something upstream is rejecting every note.

---

## Scan-failure alerts

When a non-dry scan ends with `sent == 0` and `errors > 0`, the scanner sends a no-button warning to the review chat. A milder alert fires when only some notes failed. Both alerts are best-effort and never break the scan.

Z.AI completion requests retry transient HTTP 429/5xx and transport failures within `ZAI_MAX_RETRIES`. Notion API calls retry transient 429/5xx and connection/timeout errors inside the bounded `NOTION_RETRY_BUDGET_SECONDS` budget. Every Notion request also has explicit connect/read timeouts.

Example log shapes:

```
Z.AI completion request failed with HTTP 403: ...
Notion API error 404 during get_stale_notes: {"object":"error",...}
```

Response bodies are bounded and credentials are never logged.

---

## Diagnostic playbook: "the janitor went silent"

1. **Is the scheduler firing?** `journalctl -u notion-janitor | grep "Weekly scan complete"` should show one line per Monday.
2. **Are scans erroring?** Inspect recent `scan_runs` and `grep -E "ERROR|API error|Z.AI"` in the logs.
3. **When did it last actually work?** Check the startup `Last successful scan` line or `StateStore().last_successful_scan()`.
4. **Did the alert fire?** If `sent == 0` and `errors > 0` but no Telegram alert arrived, Telegram itself may be unreachable.
5. **Is Z.AI configured?** The required model is `glm-5.3-flash` with `reasoning_effort=low`; a missing `ZAI_API_KEY`, HTTP authentication failure or empty completion is a hard failure rather than a fallback.

---

## Linting and tests

```bash
.venv/bin/ruff check .
python3 -m pytest -q
```
