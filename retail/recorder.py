"""Writes one run to disk as it happens, then grades it when the call ends.

runs/task_<id>/<model>__<timestamp>/
    meta.json        task, model, voice, start time
    timeline.jsonl   user/agent messages and tool calls, appended live (survives a crash)
    result.json      grade, written when the session closes (or later with grade.py)
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .grader import grade

RUNS_DIR = Path(__file__).resolve().parent.parent / "runs"


class RunRecorder:
    def __init__(self, *, task: dict[str, Any] | None, model: str, voice: str) -> None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        task_dir = f"task_{task['id']}" if task else "free_play"
        self.dir = RUNS_DIR / task_dir / f"{model.replace('/', '_')}__{stamp}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.task = task
        self.events: list[dict[str, Any]] = []
        self._graded = False
        (self.dir / "meta.json").write_text(
            json.dumps({"task_id": task["id"] if task else None, "model": model, "voice": voice,
                        "started_at": stamp}, indent=2)
        )

    def add(self, event: dict[str, Any]) -> None:
        self.events.append(event)
        with (self.dir / "timeline.jsonl").open("a") as f:
            f.write(json.dumps(event) + "\n")

    def add_message(self, role: str, text: str, created_at: float) -> None:
        if text and text.strip():
            self.add({"kind": "message", "role": role, "text": text.strip(), "created_at": created_at})

    def timeline(self) -> list[dict[str, Any]]:
        # Realtime transcripts can land after a tool call that came later; order by time.
        return sorted(self.events, key=lambda e: e["created_at"])

    def finalize(self) -> dict[str, Any] | None:
        if self._graded or self.task is None:
            return None
        self._graded = True
        # DB-only at the end of the call: no network during shutdown. grade.py adds the judge.
        result = grade(self.task, self.timeline(), judge=False)
        (self.dir / "result.json").write_text(json.dumps(result, indent=2))
        return result


def load_timeline(run_dir: Path) -> list[dict[str, Any]]:
    lines = (run_dir / "timeline.jsonl").read_text().splitlines() if (run_dir / "timeline.jsonl").exists() else []
    return sorted((json.loads(line) for line in lines if line.strip()), key=lambda e: e["created_at"])
