"""Regression tests for Telegram HTML escaping."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from clients.telegram_client import TelegramClient


def _client() -> TelegramClient:
    client = TelegramClient()
    client._app = SimpleNamespace(
        bot=SimpleNamespace(
            send_message=AsyncMock(return_value=SimpleNamespace(message_id=321)),
            edit_message_text=AsyncMock(),
        )
    )
    return client


def test_review_message_escapes_notion_and_summary_html():
    client = _client()
    title = '<a href="https://example.invalid">A & B</a> "quoted"'
    project = '<b>Project & Co</b>'
    summary = 'Summary with <tag>, & and "quotes"'

    message_id = asyncio.run(client.send_review_message("note-1", title, project, summary))

    assert message_id == 321
    kwargs = client.app.bot.send_message.await_args.kwargs
    text = kwargs["text"]
    assert kwargs["parse_mode"] == "HTML"
    assert "<b>Title:</b>" in text
    assert title not in text
    assert project not in text
    assert summary not in text
    assert "&lt;a href=&quot;https://example.invalid&quot;&gt;A &amp; B&lt;/a&gt; &quot;quoted&quot;" in text
    assert "&lt;b&gt;Project &amp; Co&lt;/b&gt;" in text
    assert "Summary with &lt;tag&gt;, &amp; and &quot;quotes&quot;" in text


def test_confirmation_edits_escape_titles():
    client = _client()
    title = '<a href="https://example.invalid">A & B</a> "quoted"'

    asyncio.run(client.edit_to_archived(321, title))
    asyncio.run(client.edit_to_kept(321, title))

    archived_text = client.app.bot.edit_message_text.await_args_list[0].kwargs["text"]
    kept_text = client.app.bot.edit_message_text.await_args_list[1].kwargs["text"]
    assert title not in archived_text
    assert title not in kept_text
    assert "&lt;a href=&quot;https://example.invalid&quot;&gt;A &amp; B&lt;/a&gt; &quot;quoted&quot;" in archived_text
    assert "&lt;a href=&quot;https://example.invalid&quot;&gt;A &amp; B&lt;/a&gt; &quot;quoted&quot;" in kept_text
