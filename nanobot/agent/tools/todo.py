"""Todo tool for agent-managed task list."""

from __future__ import annotations

import datetime
import re
import time
from typing import Any

from nanobot.agent.tools.base import Tool
from nanobot.todo.store import TodoStore


def _fmt_ms(ms: int | None) -> str:
    if not ms:
        return ""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ms / 1000))


class TodoTool(Tool):
    """Manage todo items and reminder metadata."""

    def __init__(self, store: TodoStore):
        self._store = store
        self._channel = ""
        self._chat_id = ""

    def set_context(self, channel: str, chat_id: str) -> None:
        self._channel = channel
        self._chat_id = chat_id

    @property
    def name(self) -> str:
        return "todo"

    @property
    def description(self) -> str:
        return "Manage todo tasks. Actions: add, list, done, remove."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "list", "done", "remove"]},
                "title": {"type": "string"},
                "notes": {"type": "string"},
                "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                "tags": {"type": "array", "items": {"type": "string"}},
                "due_iso": {"type": "string"},
                "item_id": {"type": "string"},
                "done_index": {"type": "integer", "minimum": 1},
                "done_text": {"type": "string"},
                "reminder_every_seconds": {"type": "integer", "minimum": 300},
                "include_done": {"type": "boolean"},
            },
            "required": ["action"],
        }

    async def execute(
        self,
        action: str,
        title: str = "",
        notes: str = "",
        priority: str = "medium",
        tags: list[str] | None = None,
        due_iso: str | None = None,
        item_id: str | None = None,
        done_index: int | None = None,
        done_text: str | None = None,
        reminder_every_seconds: int = 3600,
        include_done: bool = False,
        **kwargs: Any,
    ) -> str:
        if action == "add":
            return self._add(
                title=title,
                notes=notes,
                priority=priority,
                tags=tags or [],
                due_iso=due_iso,
                reminder_every_seconds=reminder_every_seconds,
            )
        if action == "list":
            return self._list(include_done=include_done)
        if action == "done":
            return self._done(item_id=item_id, done_index=done_index, done_text=done_text)
        if action == "remove":
            return self._remove(item_id=item_id)
        return f"Unknown action: {action}"

    def _add(
        self,
        *,
        title: str,
        notes: str,
        priority: str,
        tags: list[str],
        due_iso: str | None,
        reminder_every_seconds: int,
    ) -> str:
        if not title.strip():
            return "Error: title is required for add"
        if not self._channel or not self._chat_id:
            return "Error: no session context (channel/chat_id)"
        due_at_ms = None
        if due_iso:
            try:
                due_at_ms = int(datetime.datetime.fromisoformat(due_iso).timestamp() * 1000)
            except Exception:
                return "Error: due_iso must be ISO format, e.g. 2026-02-16T21:00:00"
        item = self._store.add_item(
            title=title.strip(),
            notes=notes.strip(),
            priority=priority,
            tags=[t.strip() for t in tags if t.strip()],
            due_at_ms=due_at_ms,
            channel=self._channel,
            to=self._chat_id,
            reminder_every_seconds=reminder_every_seconds,
        )
        return (
            f"Todo created: [{item['id']}] {item['title']} "
            f"(priority={item['priority']}, remind every {reminder_every_seconds}s)"
        )

    def _list(self, *, include_done: bool) -> str:
        if self._channel and self._chat_id and not include_done:
            items = self._store.list_open_for_target(self._channel, self._chat_id)
        else:
            items = self._store.list_items(include_done=include_done)
        if not items:
            return "No todo items."
        lines = []
        for idx, i in enumerate(items, 1):
            rem = i.get("reminder") or {}
            rem_text = "off"
            if rem.get("enabled"):
                rem_text = f"every {rem.get('everySeconds')}s"
            due = _fmt_ms(i.get("dueAtMs"))
            due_text = f", due {due}" if due else ""
            lines.append(
                f"{idx}. [{i.get('id')}] {i.get('title')} "
                f"(status={i.get('status')}, priority={i.get('priority')}{due_text}, reminder={rem_text})"
            )
        return "Todo list:\n" + "\n".join(lines)

    def _parse_done_index(self, text: str) -> int | None:
        # Support "第一项", "第1项", "1", "1st", etc.
        t = text.strip()
        m = re.search(r"第\s*(\d+)\s*项", t)
        if m:
            return int(m.group(1))
        m = re.search(r"\b(\d+)(?:st|nd|rd|th)?\b", t, flags=re.IGNORECASE)
        if m:
            return int(m.group(1))
        cn = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
        m = re.search(r"第([一二三四五六七八九十])项", t)
        if m:
            return cn.get(m.group(1))
        return None

    def _done(
        self,
        *,
        item_id: str | None,
        done_index: int | None,
        done_text: str | None,
    ) -> str:
        target_id = item_id
        if not target_id:
            if done_index is None and done_text:
                done_index = self._parse_done_index(done_text)
            if done_index is not None:
                if not self._channel or not self._chat_id:
                    return "Error: no session context (channel/chat_id)"
                open_items = self._store.list_open_for_target(self._channel, self._chat_id)
                if done_index < 1 or done_index > len(open_items):
                    return f"Error: done_index out of range (1..{len(open_items)})"
                target_id = open_items[done_index - 1].get("id")
        if not target_id:
            return "Error: provide item_id, done_index, or done_text (e.g. 完成第一项)"
        item = self._store.mark_done(target_id)
        if not item:
            return f"Todo {target_id} not found"
        return f"Asuna 记好啦，这项已完成: {item['title']} ({item['id']})"

    def _remove(self, *, item_id: str | None) -> str:
        if not item_id:
            return "Error: item_id is required for remove"
        removed = self._store.remove(item_id)
        if not removed:
            return f"Todo {item_id} not found"
        return f"Removed todo {item_id}"
