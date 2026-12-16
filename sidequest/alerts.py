"""Mac notifications for failures that would otherwise go unnoticed.

A problem that repeats (the worker runs every 5 minutes) alerts once, after it has lasted a while, and again
when it clears. State lives in data/alerts.json.
"""
import json
import subprocess
import time
from pathlib import Path


def notify(title: str, message: str) -> None:
    """A macOS notification (best effort)."""
    script = f"display notification {json.dumps(message)} with title {json.dumps(title)} sound name \"Glass\""
    subprocess.run(["osascript", "-e", script], capture_output=True)


class Alerts:
    def __init__(self, root: Path, send=notify, clock=time.time):
        self.path = root / "data" / "alerts.json"
        self.send, self.clock = send, clock

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _save(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(state, indent=2))

    def failing(self, key: str, title: str, message: str, after_minutes: float = 0) -> None:
        """Record that `key` is failing; notify once it has failed for `after_minutes`."""
        state = self._load()
        now = self.clock()
        s = state.setdefault(key, {"since": now, "alerted": False})
        if not s["alerted"] and now - s["since"] >= after_minutes * 60:
            minutes = int((now - s["since"]) // 60)
            self.send(title, message + (f" (failing for {minutes} min)" if minutes else ""))
            s["alerted"] = True
        self._save(state)

    def ok(self, key: str, title: str, message: str) -> None:
        """`key` works again: say so if we had alerted about it."""
        state = self._load()
        s = state.pop(key, None)
        if s is None:
            return
        if s["alerted"]:
            self.send(title, message)
        self._save(state)
