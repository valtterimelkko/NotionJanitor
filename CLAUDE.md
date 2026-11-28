# AGENTS.md — Notion Janitor
> `AGENTS.md` and `CLAUDE.md` are byte-identical. Edit `AGENTS.md`, then `cp AGENTS.md CLAUDE.md`.

## Purpose

Notion Janitor is a self-hosted weekly Ultimate Brain notes-review service: it scans stale Notion notes, summarises them through a plain Z.AI text completion, sends Telegram Keep/Archive reviews, and applies the chosen action in Notion.

## Binding rules

1. Keep `AGENTS.md` and `CLAUDE.md` byte-identical on every guide edit.
2. Keep stale-pending expiry at 13 days: `scanner.py` calls `clear_stale_pending(days=13)` and `state.py` defaults to 13.

## Start here

| If you need … | Read … |
|---|---|
| Project overview, configuration table and quick start | `README.md` |
| Runtime configuration defaults | `config.py` |
| Scanner, callback and state behaviour | `logic/scanner.py`, `logic/action_handler.py`, `state.py` |
| Z.AI, Notion or Telegram client details | `clients/zai_summariser.py`, `clients/notion_client.py`, `clients/telegram_client.py` |
| Log sinks, scan history and failure diagnosis | `docs/OBSERVABILITY.md` |
| Service operation and manual run commands | `docs/MAINTAINER-RUNBOOK.md` |
| The orphan diagnostic credential fallback rationale | `docs/MAINTAINER-RUNBOOK.md` |
| Service hardening and deployment layout | `systemd/notion-janitor.service`, `docs/MAINTAINER-RUNBOOK.md` |

## Validate & commit

```bash
python3 -m pytest -q
.venv/bin/ruff check .
guide-check repo .
```

Use strict TDD for behaviour changes. Do not restart the live service or edit the live checkout from a development worktree; deployment and restart belong to the operator/parent process. Commit explicit task-owned paths only.

## Current state

Operational state and the current self-hosted layout are documented in `docs/MAINTAINER-RUNBOOK.md`; diagnostic and observability behaviour is in `docs/OBSERVABILITY.md`.
