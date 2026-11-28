"""Central configuration for Notion Janitor."""

import os
from pathlib import Path

# Base paths
BASE_DIR = Path(__file__).parent.resolve()
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw is not None and raw != "" else default


def _float_env(name: str, default: float) -> float:
    raw = os.environ.get(name)
    return float(raw) if raw is not None and raw != "" else default


# Notion
NOTION_TOKEN = os.environ.get("NOTION_TOKEN", "")
NOTION_DATABASE_ID = os.environ.get("NOTION_DATABASE_ID", "")
NOTION_API_BASE = "https://api.notion.com/v1"
# Seconds a single Notion API call may spend retrying transient failures
# (429/5xx, connection/timeout errors). Bounded — never an endless loop.
NOTION_RETRY_BUDGET_SECONDS = _float_env("NOTION_RETRY_BUDGET_SECONDS", 120.0)
NOTION_CONNECT_TIMEOUT_SECONDS = _float_env("NOTION_CONNECT_TIMEOUT_SECONDS", 5.0)
NOTION_READ_TIMEOUT_SECONDS = _float_env("NOTION_READ_TIMEOUT_SECONDS", 30.0)

# Z.AI plain-text summarisation
ZAI_API_KEY = os.environ.get("ZAI_API_KEY", "")
ZAI_API_BASE = os.environ.get(
    "ZAI_API_BASE", "https://api.z.ai/api/coding/paas/v4"
)
ZAI_REQUEST_TIMEOUT_SECONDS = _float_env("ZAI_REQUEST_TIMEOUT_SECONDS", 30.0)
ZAI_MAX_RETRIES = _int_env("ZAI_MAX_RETRIES", 2)
# Pinned model; the environment override exists so a Z.AI catalogue change is a
# config edit rather than a code change.
ZAI_MODEL_ID = os.environ.get("ZAI_MODEL_ID", "glm-5.3-flash")
SUMMARISER_MAX_CONTENT_CHARS = _int_env(
    "SUMMARISER_MAX_CONTENT_CHARS", 120_000
)

# Telegram
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = _int_env("TELEGRAM_CHAT_ID", 0)
TELEGRAM_OWNER_USER_ID = _int_env("TELEGRAM_OWNER_USER_ID", 0)

# Scanner behaviour
CUTOFF_DAYS = _int_env("CUTOFF_DAYS", 60)
# Per-type limit: applied separately to project-linked notes and orphan notes.
# Total weekly messages = STALE_NOTE_LIMIT * 2.
STALE_NOTE_LIMIT = _int_env("STALE_NOTE_LIMIT", 13)
SCHEDULE_DAY = os.environ.get("SCHEDULE_DAY", "mon")  # APScheduler day name
SCHEDULE_HOUR = _int_env("SCHEDULE_HOUR", 9)
SCHEDULE_MINUTE = _int_env("SCHEDULE_MINUTE", 0)

# State DB
STATE_DB_PATH = Path(os.environ.get("STATE_DB_PATH", str(DATA_DIR / "janitor.db")))

# Logging
LOG_FILE = Path(os.environ.get("LOG_FILE", "/var/log/notion-janitor.log"))
