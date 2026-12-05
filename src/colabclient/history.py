"""Structured session history and runtime statistics.

Events are persisted as JSON Lines so state survives process restarts and can be
exported as .ipynb / .md / .txt / .jsonl. Timings (uptime, idle time, last
command time, per-command duration) are derived from the event stream.
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .config import Config


def now_ts() -> float:
    return time.time()


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


class HistoryStore:
    """Append-only JSONL event log with derived statistics."""

    def __init__(self, config: Optional[Config] = None, session_name: Optional[str] = None):
        self.config = config or Config()
        self.dir = self.config.home / "history"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.session = session_name or self._current_session()
        self.path = self.dir / f"{self.session}.jsonl"

    def _current_session(self) -> str:
        state = self.config.load_state()
        sid = state.get("session_id")
        if not sid:
            sid = uuid.uuid4().hex[:12]
            state["session_id"] = sid
            state.setdefault("session_started_at", now_ts())
            self.config.save_state(state)
        return sid

    # -- writing ------------------------------------------------------------
    def emit(self, event: str, **fields: Any) -> dict:
        record = {
            "id": uuid.uuid4().hex,
            "session": self.session,
            "event": event,
            "ts": now_ts(),
            "time": iso(now_ts()),
            **fields,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def session_started(self, endpoint: str, accelerator: str, **extra: Any) -> dict:
        return self.emit("session_started", endpoint=endpoint, accelerator=accelerator, **extra)

    def command(self, code: str, *, duration: float = 0.0, status: str = "ok",
                outputs: Optional[list] = None, **extra: Any) -> dict:
        return self.emit(
            "command", code=code, duration=duration, status=status,
            outputs=outputs or [], **extra,
        )

    def file_transfer(self, action: str, local: str, remote: str, **extra: Any) -> dict:
        return self.emit("file_transfer", action=action, local=local, remote=remote, **extra)

    def note(self, text: str, **extra: Any) -> dict:
        return self.emit("note", text=text, **extra)

    def session_ended(self, **extra: Any) -> dict:
        return self.emit("session_ended", **extra)

    # -- reading ------------------------------------------------------------
    def events(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def stats(self) -> dict:
        """Derive all timing and usage statistics from the event stream."""
        events = self.events()
        state = self.config.load_state()
        now = now_ts()

        starts = [e for e in events if e.get("event") == "session_started"]
        ends = [e for e in events if e.get("event") == "session_ended"]
        commands = [e for e in events if e.get("event") == "command"]
        transfers = [e for e in events if e.get("event") == "file_transfer"]

        started = starts[0]["ts"] if starts else state.get("session_started_at", now)
        ended = ends[-1]["ts"] if ends else None
        uptime = (ended or now) - started

        last_cmd = commands[-1] if commands else None
        last_cmd_ts = last_cmd["ts"] if last_cmd else None
        idle = now - last_cmd_ts if last_cmd_ts else now - started
        if ended:
            idle = min(idle, ended - (last_cmd_ts or started))

        durations = [c.get("duration", 0.0) for c in commands]
        statuses: dict[str, int] = {}
        for c in commands:
            s = c.get("status", "unknown")
            statuses[s] = statuses.get(s, 0) + 1

        return {
            "session": self.session,
            "started_at": iso(started),
            "ended_at": iso(ended) if ended else None,
            "uptime_seconds": round(uptime, 2),
            "uptime_human": human_duration(uptime),
            "idle_seconds": round(idle, 2),
            "idle_human": human_duration(idle),
            "last_command_at": iso(last_cmd_ts) if last_cmd_ts else None,
            "last_command_ago": human_duration(now - last_cmd_ts) if last_cmd_ts else None,
            "last_command": last_cmd.get("code") if last_cmd else None,
            "command_count": len(commands),
            "total_execution_seconds": round(sum(durations), 2),
            "avg_command_seconds": round(sum(durations) / len(durations), 3) if durations else 0.0,
            "max_command_seconds": round(max(durations), 3) if durations else 0.0,
            "command_statuses": statuses,
            "file_transfer_count": len(transfers),
            "uploads": sum(1 for t in transfers if t.get("action") == "upload"),
            "downloads": sum(1 for t in transfers if t.get("action") == "download"),
            "event_count": len(events),
            "active": ended is None and bool(state.get("endpoint")),
            "endpoint": state.get("endpoint"),
            "accelerator": (starts[0].get("accelerator") if starts else state.get("accelerator")),
        }

    # -- export -------------------------------------------------------------
    def export(self, fmt: str = "jsonl") -> str:
        events = self.events()
        if fmt == "jsonl":
            return "\n".join(json.dumps(e, ensure_ascii=False) for e in events)
        if fmt == "txt":
            lines = []
            for e in events:
                lines.append(f"[{e['time']}] {e['event'].upper()}")
                if e.get("code"):
                    lines.append(e["code"])
                    lines.append("-" * 40)
            return "\n".join(lines)
        if fmt == "md":
            lines = ["# Colab Session Log", "", f"Session: `{self.session}`", ""]
            s = self.stats()
            lines += [
                "| Metric | Value |", "|---|---|",
                f"| Uptime | {s['uptime_human']} |",
                f"| Idle | {s['idle_human']} |",
                f"| Commands | {s['command_count']} |",
                f"| Last command | {s['last_command_at'] or '-'} |", "",
            ]
            for e in events:
                lines.append(f"## [{e['time']}] {e['event']}")
                if e.get("code"):
                    lines.append("```python")
                    lines.append(e["code"])
                    lines.append("```")
                for out in e.get("outputs", []):
                    text = out.get("text") or str(out.get("data", {}).get("text/plain", ""))
                    if text:
                        lines.append("```text")
                        lines.append(text.rstrip())
                        lines.append("```")
                lines.append("")
            return "\n".join(lines)
        if fmt == "ipynb":
            cells = []
            for e in events:
                if e.get("event") != "command":
                    continue
                outputs = []
                for out in e.get("outputs", []):
                    if out.get("output_type") == "stream":
                        outputs.append({"output_type": "stream", "name": out.get("name", "stdout"),
                                        "text": out.get("text", "").splitlines(True)})
                    elif "data" in out:
                        outputs.append({"output_type": out.get("output_type", "execute_result"),
                                        "data": out["data"], "execution_count": 1,
                                        "metadata": {}})
                cells.append({
                    "cell_type": "code", "execution_count": len(cells) + 1,
                    "metadata": {"colabclient_ts": e.get("time")},
                    "outputs": outputs, "source": e.get("code", "").splitlines(True),
                })
            return json.dumps({
                "cells": cells,
                "metadata": {
                    "kernelspec": {"display_name": "Colab Python 3", "language": "python", "name": "python3"},
                    "colabclient": self.stats(),
                },
                "nbformat": 4, "nbformat_minor": 5,
            }, ensure_ascii=False, indent=1)
        raise ValueError(f"Unsupported format: {fmt}")

    def save(self, path: str | Path, fmt: Optional[str] = None) -> Path:
        target = Path(path)
        fmt = fmt or target.suffix.lstrip(".").lower()
        if fmt == "ipynb":
            target.write_text(self.export("ipynb"), encoding="utf-8")
        elif fmt == "md":
            target.write_text(self.export("md"), encoding="utf-8")
        elif fmt == "txt":
            target.write_text(self.export("txt"), encoding="utf-8")
        else:
            target.write_text(self.export("jsonl"), encoding="utf-8")
        return target

    def all_sessions(self) -> list[str]:
        return sorted(p.stem for p in self.dir.glob("*.jsonl"))


def human_duration(seconds: float) -> str:
    """Format seconds as a compact human-readable duration."""
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {sec}s"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h"
