# Maintainer Runbook

Use the public [`../README.md`](../README.md) for project overview and adoption. Use this file for the self-hosted operational workflow.

## Core behaviour

- **Weekly Scanner**: every Monday at 09:00, run two sub-queries against the Notes database:
  - project-linked stale notes, up to `STALE_NOTE_LIMIT` (default 13), oldest-first
  - orphan stale notes, up to `STALE_NOTE_LIMIT`, oldest-first
  - both result sets are summarised by `glm-5.3-flash` through a plain Z.AI text-completion call and sent as Telegram review messages
- **Action Taker**: Telegram callbacks are accepted only from the configured review chat, optionally only from `TELEGRAM_OWNER_USER_ID`, and only while the note is still pending. The pending row is claimed atomically before the corresponding Notion mutation.

The two-pass query prevents a large project-linked backlog from hiding orphan quick captures.

## Stack

- Python 3.12
- `python-telegram-bot`
- `requests` (Notion/Telegram HTTP)
- `httpx` (async Z.AI chat completions)
- `apscheduler`
- `sqlite3`
- `systemd`

## Typical local commands

Run once in dry-run mode (safe; it does not send Telegram messages or mutate Notion):

```bash
cd /opt/notionjanitor
set -a; source /etc/notion-janitor/notion-janitor.env; set +a
.venv/bin/python main.py --dry-run --run-once
```

Run the weekly process immediately in live mode (sends real Telegram review messages and records each candidate as pending):

```bash
cd /opt/notionjanitor
set -a; source /etc/notion-janitor/notion-janitor.env; set +a
timeout --foreground 900 .venv/bin/python main.py --run-once
```

`--run-once` performs the complete scan and then exits; it does not start a second Telegram polling loop. The normal Monday schedule runs inside the long-lived systemd service.

Run tests:

```bash
python3 -m pytest -q
```

## Local state

The app keeps a small SQLite state DB to track pending reviews, processed notes and scan history. In the hardened service layout it is `/var/lib/notion-janitor/janitor.db`; local development may use `data/janitor.db` through `STATE_DB_PATH`.

### Orphan diagnostic credential fallback

`diagnose_orphans.py` is a gitignored, manually run, root-only diagnostic. When its normal `.env`-sourced variables are absent, it intentionally reads `/etc/keep-to-notion/env.conf` because this host historically stores the same Notion integration credential there for the owner. That fallback is only operator convenience for the manual diagnostic; the long-running `notion-janitor` service never uses it and must receive its configuration through `EnvironmentFile=/etc/notion-janitor/notion-janitor.env`.

## Observability

Full guide: [`OBSERVABILITY.md`](OBSERVABILITY.md). Quick reference:

- **Logs:** journald is primary (`journalctl -u notion-janitor`); the rotated file is `/var/log/notion-janitor/notion-janitor.log`.
- **Per-scan summary:** every run logs `Weekly scan complete`. `sent: 0` with `errors > 0` means an upstream outage; `sent: 0` with `errors: 0` is benign.
- **Run history:** the `scan_runs` table records every run. `StateStore().last_successful_scan()` returns the last non-dry run that sent messages.
- **Failure alert:** a total failure posts a warning to the Telegram review chat.
- **API errors:** Z.AI/Notion failures are logged with bounded diagnostic detail. Check `Z.AI completion` or `Notion API error` log entries.

## Hardened systemd layout

The example unit in `systemd/notion-janitor.service` runs as dedicated user/group `notion-janitor` and expects:

- code and venv: `/opt/notionjanitor`
- environment/secrets: `/etc/notion-janitor/notion-janitor.env`
- state: `/var/lib/notion-janitor`
- logs: `/var/log/notion-janitor`

The unit uses `NoNewPrivileges=yes`, `PrivateTmp=yes`, kernel/control-group protections, `RestrictSUIDSGID=yes`, an empty capability set, `ProtectSystem=strict`, `ProtectHome=yes`, and write access only to the state/log paths. It does not depend on Pi Web UI.

Migration is a deliberate deployment step, not something a code edit can perform safely by itself: create the dedicated user and directories, install/copy the code and venv into `/opt/notionjanitor`, move the environment file into `/etc/notion-janitor`, add `ZAI_API_KEY`, copy any existing state database if history should be retained, then daemon-reload and restart the service. The parent/operator performing deployment owns that live migration.

Verify the installed schedule and service:

```bash
systemctl is-enabled notion-janitor.service
systemctl show notion-janitor.service -p ExecStart -p EnvironmentFiles -p After -p Wants -p User -p ProtectSystem -p ProtectHome
systemctl status notion-janitor.service
journalctl -u notion-janitor.service -n 100 --no-pager
```

After changing the environment file or unit, apply it with:

```bash
sudo systemctl daemon-reload
sudo systemctl restart notion-janitor.service
```

The service is a long-lived Telegram-polling process; callback handling remains available after a manual `--run-once` batch.
