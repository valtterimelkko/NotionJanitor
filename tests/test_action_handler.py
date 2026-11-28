"""Unit tests for ActionHandler callback parsing and pending-review enforcement."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import logic.action_handler as action_handler_module
from logic.action_handler import ActionHandler
from state import StateStore


class TestParseCallback:
    def test_keep_parsing(self):
        handler = ActionHandler(dry_run=True)
        result = handler.parse_callback(
            "keep:abc123",
            "🗑 Stale Note Review\n\nTitle: My Test Note\nProject: Serveri\n\nSummary: A note about testing",
        )
        assert result["action"] == "keep"
        assert result["note_id"] == "abc123"
        assert result["title"] == "My Test Note"

    def test_archive_parsing(self):
        handler = ActionHandler(dry_run=True)
        result = handler.parse_callback(
            "archive:xyz789",
            "🗑 Stale Note Review\n\nTitle: Another Note\nProject: n8n\n\nSummary: Some summary",
        )
        assert result["action"] == "archive"
        assert result["note_id"] == "xyz789"
        assert result["title"] == "Another Note"

    def test_fallback_title(self):
        handler = ActionHandler(dry_run=True)
        result = handler.parse_callback("keep:123", "No title here at all")
        assert result["title"] == "this note"

    def test_malformed_callback(self):
        handler = ActionHandler(dry_run=True)
        result = handler.parse_callback("garbage", "Title: Note\n")
        assert result["action"] == "garbage"
        assert result["note_id"] == ""


class TestPendingReviewEnforcement:
    def _handler(self, tmp_path, mocker):
        handler = ActionHandler(dry_run=False)
        handler.state = StateStore(db_path=tmp_path / "state.db")
        handler.notion = SimpleNamespace(
            archive_note=mocker.Mock(name="archive_note"),
            append_kept_block=mocker.Mock(),
        )
        handler.telegram = SimpleNamespace(
            edit_to_archived=AsyncMock(),
            edit_to_kept=AsyncMock(),
        )
        return handler

    def test_callback_for_note_that_is_not_pending_does_not_mutate_notion(self, tmp_path, mocker):
        handler = self._handler(tmp_path, mocker)

        asyncio.run(handler.handle("archive", "missing-note", "Missing", 123))

        handler.notion.archive_note.assert_not_called()
        handler.telegram.edit_to_archived.assert_not_called()

    def test_replayed_archive_callback_does_not_mutate_notion_twice(self, tmp_path, mocker):
        handler = self._handler(tmp_path, mocker)
        handler.state.add_pending("note-1", "Title", "Project", "Summary", 123)

        asyncio.run(handler.handle("archive", "note-1", "Title", 123))
        asyncio.run(handler.handle("archive", "note-1", "Title", 123))

        handler.notion.archive_note.assert_called_once_with("note-1")
        handler.telegram.edit_to_archived.assert_awaited_once()

    def test_notion_mutation_is_dispatched_through_asyncio_to_thread(self, tmp_path, mocker):
        handler = self._handler(tmp_path, mocker)
        handler.state.add_pending("note-1", "Title", "Project", "Summary", 123)
        calls = []

        async def fake_to_thread(func, *args, **kwargs):
            name = getattr(func, "__name__", None) or getattr(func, "_mock_name", None)
            calls.append(name)
            return func(*args, **kwargs)

        mocker.patch.object(action_handler_module.asyncio, "to_thread", fake_to_thread)

        asyncio.run(handler.handle("archive", "note-1", "Title", 123))

        assert calls == ["archive_note"]
