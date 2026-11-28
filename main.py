"""Entry point for Notion Janitor.

Starts two things concurrently:
1. APScheduler — triggers the Weekly Scanner every Monday at 09:00
2. python-telegram-bot polling loop — handles Keep/Archive button clicks
"""

import argparse
import asyncio
import logging
from logging.handlers import RotatingFileHandler
import sys
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ContextTypes,
)

from config import (
    SCHEDULE_DAY,
    SCHEDULE_HOUR,
    SCHEDULE_MINUTE,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TELEGRAM_OWNER_USER_ID,
)
from logic.action_handler import ActionHandler
from logic.scanner import WeeklyScanner
from state import StateStore

# ------------------------------------------------------------------
# Logging setup
# ------------------------------------------------------------------
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


def setup_logging(log_to_file: bool = True, log_file: str | Path | None = None) -> None:
    handlers = [logging.StreamHandler(sys.stdout)]
    file_sink_error: OSError | None = None
    if log_to_file:
        from config import LOG_FILE

        path = Path(log_file) if log_file else LOG_FILE
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            handlers.append(
                RotatingFileHandler(
                    path,
                    maxBytes=5 * 1024 * 1024,  # 5 MiB per file before rolling over
                    backupCount=5,
                    encoding="utf-8",
                )
            )
        except OSError as exc:
            # journald (stdout) is the primary sink. A sandboxed or hardened
            # unit can make LOG_FILE unwritable; losing the secondary file sink
            # must not stop the weekly scanner from running.
            file_sink_error = exc

    logging.basicConfig(
        level=logging.INFO,
        format=LOG_FORMAT,
        handlers=handlers,
        force=True,
    )

    if file_sink_error is not None:
        logging.getLogger(__name__).warning(
            "File log sink unavailable (%s); logging to journald/stdout only",
            file_sink_error,
        )

    # Avoid vendor HTTP request logs leaking sensitive URLs/tokens into journals.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


# ------------------------------------------------------------------
# Telegram callback handler
# ------------------------------------------------------------------
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle Keep/Archive button clicks."""
    query = update.callback_query
    if query is None or query.data is None:
        return

    logger = logging.getLogger(__name__)
    message = query.message
    chat_id = message.chat.id if message is not None and message.chat is not None else None
    user_id = query.from_user.id if query.from_user is not None else None
    if chat_id != TELEGRAM_CHAT_ID:
        logger.warning("Ignoring callback from unconfigured chat %s", chat_id)
        return
    if TELEGRAM_OWNER_USER_ID and user_id != TELEGRAM_OWNER_USER_ID:
        logger.warning("Ignoring callback from unconfigured Telegram user %s", user_id)
        return

    await query.answer()  # Stop the button from spinning

    handler = ActionHandler(dry_run=context.bot_data.get("dry_run", False))
    parsed = handler.parse_callback(query.data, query.message.text if query.message else "")

    logger.info(
        "Callback received: action=%s note_id=%s title=%s",
        parsed["action"],
        parsed["note_id"],
        parsed["title"],
    )

    await handler.handle(
        action=parsed["action"],
        note_id=parsed["note_id"],
        title=parsed["title"],
        message_id=query.message.message_id if query.message else 0,
    )


# ------------------------------------------------------------------
# Scheduler job
# ------------------------------------------------------------------
async def run_scanner(dry_run: bool = False) -> None:
    """APScheduler job wrapper."""
    scanner = WeeklyScanner(dry_run=dry_run)
    try:
        await scanner.run()
    finally:
        await scanner.close()


# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------
async def main() -> None:
    # Imported here rather than at module level: the scheduler is only needed
    # when running the service, so `main` (and the callback handler/logging it
    # exposes) stays importable without that dependency installed.
    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    parser = argparse.ArgumentParser(description="Notion Janitor")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run scanner without mutating Notion or sending real Telegram messages",
    )
    parser.add_argument(
        "--run-once",
        action="store_true",
        help="Run the scanner once immediately and exit (for testing)",
    )
    args = parser.parse_args()

    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("Starting Notion Janitor — dry_run=%s", args.dry_run)

    # Health signal at startup: when did we last successfully send review messages?
    try:
        last = StateStore().last_successful_scan()
        logger.info(
            "Last successful scan: %s",
            f"{last['finished_at']} ({last['sent']} sent)" if last else "none recorded yet",
        )
    except Exception as exc:
        logger.warning("Could not read last successful scan: %s", exc)

    if args.run_once:
        await run_scanner(dry_run=args.dry_run)
        return

    # Build the Telegram application (polling mode — no webhook)
    telegram_app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .build()
    )
    telegram_app.bot_data["dry_run"] = args.dry_run
    telegram_app.add_handler(CallbackQueryHandler(on_callback))

    # Scheduler
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        run_scanner,
        "cron",
        day_of_week=SCHEDULE_DAY,
        hour=SCHEDULE_HOUR,
        minute=SCHEDULE_MINUTE,
        kwargs={"dry_run": args.dry_run},
        id="weekly_scan",
        replace_existing=True,
    )
    scheduler.start()
    logger.info(
        "Scheduler active — next scan: %s %02d:%02d",
        SCHEDULE_DAY, SCHEDULE_HOUR, SCHEDULE_MINUTE,
    )

    # Start polling (blocks until interrupted)
    await telegram_app.initialize()
    await telegram_app.start()
    await telegram_app.updater.start_polling(drop_pending_updates=True)
    logger.info("Telegram polling started")

    # Keep the event loop alive
    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Shutting down...")
    finally:
        await telegram_app.updater.stop()
        await telegram_app.stop()
        await telegram_app.shutdown()
        scheduler.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
