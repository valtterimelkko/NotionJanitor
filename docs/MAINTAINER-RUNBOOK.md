# Maintainer Runbook

This document preserves the original maintainer-facing operational notes that used to live in the root README.

Use the public [`../README.md`](../README.md) for project overview, story, and adoption. Use this file for the original self-hosted operational workflow.

## Original summary

Notion Janitor is local Python automation for Ultimate Brain cleanup.
It replaced the earlier n8n-based Weekly Scanner + Action Taker workflows.

## Core behaviour

- **Weekly Scanner**: every Monday at 09:00, run two sub-queries against the Notes database:
  - **Pass 1 — project-linked notes**: up to `STALE_NOTE_LIMIT` (default 13) stale notes that have a Project relation, sorted oldest-first
  - **Pass 2 — orphan notes**: up to `STALE_NOTE_LIMIT` stale notes with *no* Project relation, sorted oldest-first
  - Results from both passes are summarised by GLM-5.3 Flash (zai) through a plain Z.AI chat completion and sent as Telegram review messages (up to `STALE_NOTE_LIMIT * 2 = 26` per week)
- **Action Taker**: listen for Telegram button clicks via long polling, then archive the note or append a kept marker block. A callback is only acted on when it comes from the configured review chat (`TELEGRAM_CHAT_ID`), and — when `TELEGRAM_OWNER_USER_ID` is set — from that user; the matching `pending_reviews` row is claimed atomically before any Notion mutation, so a stale or replayed press is ignored.

### Why two sub-queries?

A single oldest-first query silently excludes orphan notes (quick captures never linked to a project) when the project-linked backlog exceeds the cap. Separate queries guarantee orphans always appear in each weekly review.

## Stack

- Python 3.12
- `python-telegram-bot`
- `requests` (Notion/Telegram HTTP)
- `httpx` (async Z.AI chat completions — no agent runtime and no tool definitions)
- `apscheduler`
- `sqlite3`
- `systemd`

## Typical local commands

Run once in dry-run mode (safe; it does not send Telegram messages or mutate
Notion):

```bash
cd /root/notionjanitor
set -a; source .env; set +a
.venv/bin/python main.py --dry-run --run-once
```

Run the weekly process immediately in live mode (sends real Telegram review
messages and records each candidate as pending):

```bash
cd /root/notionjanitor
set -a; source .env; set +a
timeout --foreground 900 .venv/bin/python main.py --run-once
```

`--run-once` performs the complete scan and then exits; it does not start a
second Telegram polling loop. Use the live command only when an immediate
review batch is wanted. The `.env` export is required for local invocations;
systemd loads the same file automatically.

Run tests:

```bash
cd /root/notionjanitor
python3 -m pytest -q
```

## Summarisation

Notes are summarised by `clients/zai_summariser.py` with a single plain chat-completion request to the Z.AI Coding Plan API (`https://api.z.ai/api/coding/paas/v4/chat/completions`), model `glm-5.3-flash` (`ZAI_MODEL_ID` overrides it if Z.AI retires that id), `reasoning_effort=low`. It needs `ZAI_API_KEY` in the environment.

The request carries no tool definitions and there is no agent session, so nothing in a note can become an action: note text is untrusted data inside one user message, and a hostile note can at worst influence the summary sentence. This is why the summariser does not go through Pi Web UI's Internal API anymore — that surface creates a full agent session with executable tools and its `POST /api/v1/sessions` payload (checked against `docs/INTERNAL-API.md`, contract 1.29) has no tool, permission or read-only field, so a non-executing session cannot be requested there.

Failures are hard failures, never silent fallbacks: a missing key, an HTTP error, a retry-exhausted 429/5xx, or a completion with no assistant text raises `SummariserError` and the scan-failure alert fires when every note fails.

## Local state

The app keeps a small SQLite state DB locally to track:
- pending review messages (auto-cleared after 13 days via `clear_stale_pending(days=13)`)
- processed notes
- `diagnose_orphans.py` — one-liner orphan diagnostic: `set -a; source .env; set +a; python3 diagnose_orphans.py`

This prevents duplicate sends within the same review window and records whether a note was kept or archived.

## Observability & health checks

Full guide: [`OBSERVABILITY.md`](OBSERVABILITY.md). Quick reference for operators:

- **Logs:** journald is the primary sink (`journalctl -u notion-janitor`); there is also a **rotated** file at `/var/log/notion-janitor.log` (rolls at 5 MiB, keeps 5 backups).
- **Per-scan summary:** every run logs `Weekly scan complete: {scanned, scanned_linked, scanned_orphans, sent, errors, cleared_stale}`. `sent: 0` with `errors > 0` means an upstream outage; `sent: 0` with `errors: 0` is benign.
- **Run history:** the `scan_runs` table in `data/janitor.db` records every run's outcome. `StateStore().last_successful_scan()` returns the last non-dry run that sent messages — also printed at every startup ("Last successful scan: …").
- **Failure alert:** a total failure (`sent == 0` and `errors > 0`) posts a ⚠️ message to the Telegram chat. This is what turns a silent outage into a loud one.
- **API errors:** Z.AI/Notion failures are logged with their HTTP status. Check `Z.AI completion` or `Notion API error` log entries.

### Orphan diagnostic credential fallback

`diagnose_orphans.py` is a gitignored, manually run, root-only diagnostic helper. When `NOTION_TOKEN` is absent from its environment (the documented way to run it is `set -a; source .env; set +a; python3 diagnose_orphans.py`), it intentionally falls back to reading `NOTION_TOKEN` from `/etc/keep-to-notion/env.conf`.

That fallback is deliberate operator convenience: this host has historically stored the same Notion integration credential there for an earlier keep-to-notion helper, and the diagnostic only ever performs read-only Notion queries. It is never used by the long-running service, which must receive its configuration through `EnvironmentFile=` only. Do not copy the pattern into application code; if the fallback is ever removed, delete this section with it.

## Scheduled service

The weekly schedule is APScheduler inside the long-lived systemd service, not a
separate `notion-janitor.timer`. The schedule is configured by
`SCHEDULE_DAY`, `SCHEDULE_HOUR`, and `SCHEDULE_MINUTE` in `.env` (the current
host is `mon`, `09:00`, using `Etc/UTC`). The service no longer depends on
`pi-web-ui.service`: summarisation is a direct Z.AI request.

Verify the installed schedule and service:

```bash
systemctl is-enabled notion-janitor.service
systemctl show notion-janitor.service -p ExecStart -p EnvironmentFiles -p After -p Wants
systemctl status notion-janitor.service
journalctl -u notion-janitor.service -n 100 --no-pager
```

The startup log records the configured next scan (for example,
`Scheduler active — next scan: mon 09:00`). After changing `.env` or the unit,
apply it with:

```bash
sudo systemctl daemon-reload
sudo systemctl restart notion-janitor.service
```

The unit is kept in `systemd/notion-janitor.service` and expects local
secrets/config in `/root/notionjanitor/.env`. It runs the app as a long-lived
Telegram-polling service; Telegram callback handling remains available after a
manual `--run-once` batch.

## Hardening the service

Hardening is deliberately split into two steps so the first one can be applied
by a plain restart, with no migration and no path changes.

**Step 1 — sandboxing that keeps the current layout (installed today).**
`systemd/notion-janitor.service` keeps `User=root`, `/root/notionjanitor` and
`EnvironmentFile=/root/notionjanitor/.env`, and adds only directives that leave
every filesystem path readable: `NoNewPrivileges=yes`, an empty capability
bounding set (the `CapabilityBoundingSet` directive), `PrivateTmp=yes`, `PrivateDevices=yes`,
`ProtectKernelTunables/Modules/Logs=yes`, `ProtectControlGroups=yes`,
`ProtectClock=yes`, `ProtectHostname=yes`, `ProtectProc=invisible`,
`RestrictSUIDSGID=yes`, `RestrictNamespaces=yes`, `RestrictRealtime=yes`,
`LockPersonality=yes`, `RemoveIPC=yes`,
`RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK`,
`SystemCallFilter=@system-service` with `SystemCallErrorNumber=EPERM`, and
`TasksMax=256`. It also drops the old `After=/Wants=pi-web-ui.service` ordering,
which the summariser no longer needs.

Validated on this host before hand-over: `systemd-analyze verify` accepts the
unit, and a disposable transient unit carrying the same properties still reads
`/root`, writes its temporary files, opens UNIX and INET sockets, resolves
names, and is denied a raw packet socket (so the sandbox is active, not
nominal). The process still runs as root, so step 1 reduces blast radius but
does not remove the root-execution finding.

**Step 2 — dedicated user and filesystem sandbox (needs a migration).**
`systemd/notion-janitor-dedicated.service` is the target unit:
`User=notion-janitor`, code in `/opt/notionjanitor`, secrets in
`/etc/notion-janitor/notion-janitor.env`, state in `/var/lib/notion-janitor`,
logs in `/var/log/notion-janitor`, plus `ProtectSystem=strict`,
`ProtectHome=yes`, `StateDirectory=` and `LogsDirectory=`. Installing it is a
deployment change, not a restart:

```bash
# 1. Account, directories, code and venv
sudo useradd --system --home /var/lib/notion-janitor --shell /usr/sbin/nologin notion-janitor
sudo install -d -o notion-janitor -g notion-janitor /var/lib/notion-janitor
sudo install -d -o notion-janitor -g notion-janitor /var/log/notion-janitor
sudo install -d -o root -g notion-janitor -m 0750 /etc/notion-janitor
sudo cp -a /root/notionjanitor /opt/notionjanitor

# 2. Secrets: move the environment file out of the checkout
sudo install -o root -g notion-janitor -m 0640 /root/notionjanitor/.env \
  /etc/notion-janitor/notion-janitor.env
# ... and point the paths this layout owns at the writable directories.
# EnvironmentFile= overrides Environment=, so a stale line here wins.
sudo sed -i 's|^STATE_DB_PATH=.*|STATE_DB_PATH=/var/lib/notion-janitor/janitor.db|; \
  s|^LOG_FILE=.*|LOG_FILE=/var/log/notion-janitor/notion-janitor.log|' \
  /etc/notion-janitor/notion-janitor.env

# 3. Keep the review history if it matters
sudo -u notion-janitor cp /root/notionjanitor/data/janitor.db \
  /var/lib/notion-janitor/janitor.db

# 4. Swap the unit and restart
sudo install -m 0644 systemd/notion-janitor-dedicated.service \
  /etc/systemd/system/notion-janitor.service
sudo systemctl daemon-reload
sudo systemctl restart notion-janitor.service
```

If the log file does end up outside the writable directories the service keeps
running on journald alone: `setup_logging()` logs `File log sink unavailable`
and continues instead of failing to start.

`ProtectHome=yes` matters in step 2: on this host `ProtectSystem=strict` alone
left `/root` writable, so the home protection is what actually closes that path.
After the migration delete `/root/notionjanitor/.env` and confirm the service
reads `/etc/notion-janitor/notion-janitor.env`
(`systemctl show notion-janitor.service -p EnvironmentFiles`).


## Z.ai key (since 2026-11-28)
The summariser calls Z.ai directly (`clients/zai_summariser.py`). `bin/notion-janitor-serve` (the unit's ExecStart) reads the key from `/root/.pi/agent/auth.json` (`.zai.key`) into the process environment at start; it is never written to `.env`, a log or the unit, so rotating the Pi zai key and restarting the service is enough. An explicit `ZAI_API_KEY` in `.env` overrides it. One-off check: `NOTION_JANITOR_SERVE_DRY_RUN=1 bin/notion-janitor-serve` prints `ZAI_API_KEY=set`.
