"""Todo storage for nanobot."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any


def now_ms() -> int:
    return int(time.time() * 1000)


class TodoStore:
    """Persistent JSON store for todo items."""

    def __init__(self, path: Path):
        self.path = path

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "items": []}
        try:
            data = json.loads(self.path.read_text())
        except Exception:
            return {"version": 1, "items": []}
        if not isinstance(data, dict):
            return {"version": 1, "items": []}
        if "version" not in data:
            data["version"] = 1
        if not isinstance(data.get("items"), list):
            data["items"] = []
        return data

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2))

    def add_item(
        self,
        *,
        title: str,
        notes: str,
        priority: str,
        tags: list[str],
        due_at_ms: int | None,
        channel: str,
        to: str,
        reminder_every_seconds: int = 1800,
    ) -> dict[str, Any]:
        data = self._load()
        ts = now_ms()
        item_id = f"td_{uuid.uuid4().hex[:8]}"
        item = {
            "id": item_id,
            "title": title,
            "notes": notes,
            "status": "open",
            "priority": priority,
            "tags": tags,
            "createdAtMs": ts,
            "updatedAtMs": ts,
            "dueAtMs": due_at_ms,
            "completedAtMs": None,
            "reminder": {
                "enabled": True,
                "kind": "every",
                "everySeconds": reminder_every_seconds,
                "cronExpr": None,
                "channel": channel,
                "to": to,
                "cronJobId": None,
                "lastNotifiedAtMs": None,
            },
        }
        data["items"].append(item)
        self._save(data)
        return item

    def list_items(self, include_done: bool = False) -> list[dict[str, Any]]:
        data = self._load()
        items = data["items"]
        if not include_done:
            items = [i for i in items if i.get("status") == "open"]
        return items

    def list_open_for_target(self, channel: str, to: str) -> list[dict[str, Any]]:
        items = self.list_items(include_done=False)
        scoped = []
        for item in items:
            reminder = item.get("reminder") or {}
            if reminder.get("channel") == channel and reminder.get("to") == to:
                scoped.append(item)
        # Stable ordering for "first/second item" semantics.
        scoped.sort(key=lambda x: int(x.get("createdAtMs") or 0))
        return scoped

    def mark_done(self, item_id: str) -> dict[str, Any] | None:
        data = self._load()
        for item in data["items"]:
            if item.get("id") == item_id:
                item["status"] = "done"
                item["completedAtMs"] = now_ms()
                item["updatedAtMs"] = now_ms()
                reminder = item.get("reminder") or {}
                reminder["enabled"] = False
                item["reminder"] = reminder
                self._save(data)
                return item
        return None

    def remove(self, item_id: str) -> bool:
        data = self._load()
        before = len(data["items"])
        data["items"] = [i for i in data["items"] if i.get("id") != item_id]
        removed = len(data["items"]) < before
        if removed:
            self._save(data)
        return removed

    def update_item(self, item: dict[str, Any]) -> None:
        data = self._load()
        for idx, cur in enumerate(data["items"]):
            if cur.get("id") == item.get("id"):
                item["updatedAtMs"] = now_ms()
                data["items"][idx] = item
                self._save(data)
                return
