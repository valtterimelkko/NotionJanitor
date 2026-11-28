"""Regression tests for Telegram callback authorisation."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import main


def _update(chat_id: int, user_id: int, answer: AsyncMock) -> SimpleNamespace:
    query = SimpleNamespace(
        data="keep:note-1",
        answer=answer,
        from_user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=chat_id),
            message_id=777,
            text="🗑 Stale Note Review\n\nTitle: A note\nProject: P\n\nSummary: S",
        ),
    )
    return SimpleNamespace(callback_query=query)


def _wired_handler(mocker):
    handler = mocker.MagicMock()
    handler.parse_callback.return_value = {"action": "keep", "note_id": "note-1", "title": "A note"}
    handler.handle = AsyncMock()
    mocker.patch.object(main, "ActionHandler", return_value=handler)
    return handler


def test_callback_from_wrong_chat_is_ignored_before_action(monkeypatch, mocker):
    monkeypatch.setattr(main, "TELEGRAM_CHAT_ID", 123456, raising=False)
    monkeypatch.setattr(main, "TELEGRAM_OWNER_USER_ID", 0, raising=False)
    handler = _wired_handler(mocker)
    answer = AsyncMock()
    context = SimpleNamespace(bot_data={"dry_run": False})

    asyncio.run(main.on_callback(_update(chat_id=999, user_id=42, answer=answer), context))

    answer.assert_not_called()
    handler.handle.assert_not_called()


def test_callback_from_wrong_user_is_ignored_when_owner_id_configured(monkeypatch, mocker):
    monkeypatch.setattr(main, "TELEGRAM_CHAT_ID", 123456, raising=False)
    monkeypatch.setattr(main, "TELEGRAM_OWNER_USER_ID", 42, raising=False)
    handler = _wired_handler(mocker)
    answer = AsyncMock()
    context = SimpleNamespace(bot_data={"dry_run": False})

    asyncio.run(main.on_callback(_update(chat_id=123456, user_id=99, answer=answer), context))

    answer.assert_not_called()
    handler.handle.assert_not_called()


def test_callback_from_configured_chat_and_owner_is_handled(monkeypatch, mocker):
    monkeypatch.setattr(main, "TELEGRAM_CHAT_ID", 123456, raising=False)
    monkeypatch.setattr(main, "TELEGRAM_OWNER_USER_ID", 42, raising=False)
    handler = _wired_handler(mocker)
    answer = AsyncMock()
    context = SimpleNamespace(bot_data={"dry_run": False})

    asyncio.run(main.on_callback(_update(chat_id=123456, user_id=42, answer=answer), context))

    answer.assert_awaited_once()
    handler.handle.assert_awaited_once_with(
        action="keep",
        note_id="note-1",
        title="A note",
        message_id=777,
    )


def test_owner_id_defaults_to_chat_only_when_unconfigured(monkeypatch, mocker):
    monkeypatch.setattr(main, "TELEGRAM_CHAT_ID", 123456, raising=False)
    monkeypatch.setattr(main, "TELEGRAM_OWNER_USER_ID", 0, raising=False)
    handler = _wired_handler(mocker)
    answer = AsyncMock()
    context = SimpleNamespace(bot_data={"dry_run": False})

    asyncio.run(main.on_callback(_update(chat_id=123456, user_id=99, answer=answer), context))

    answer.assert_awaited_once()
    handler.handle.assert_awaited_once()
