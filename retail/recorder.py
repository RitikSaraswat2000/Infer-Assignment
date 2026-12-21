"""Writes one run to disk as it happens, then grades it when the call ends.

runs/task_<id>/<model>__<timestamp>/
    meta.json        task, model, voice, start time
    timeline.jsonl   user/agent messages and tool calls, appended live (survives a crash)
    timing.jsonl     user/agent state changes and model metrics, for latency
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

    def add_timing(self, event: dict[str, Any]) -> None:
        with (self.dir / "timing.jsonl").open("a") as f:
            f.write(json.dumps(event, default=str) + "\n")

    def timeline(self) -> list[dict[str, Any]]:
        # Realtime transcripts can land after a tool call that came later; order by time.
        return sorted(self.events, key=lambda e: e["created_at"])

    def finalize(self) -> dict[str, Any] | None:
        if self._graded or self.task is None:
            return None
        self._graded = True
        # DB-only at the end of the call: no network during shutdown. grade.py adds the judge.
        result = grade(self.task, self.timeline(), judge=False)
        result["latency"] = latency_summary(self.dir)
        (self.dir / "result.json").write_text(json.dumps(result, indent=2))
        return result


def load_timeline(run_dir: Path) -> list[dict[str, Any]]:
    lines = (run_dir / "timeline.jsonl").read_text().splitlines() if (run_dir / "timeline.jsonl").exists() else []
    return sorted((json.loads(line) for line in lines if line.strip()), key=lambda e: e["created_at"])


def latency_summary(run_dir: Path) -> dict[str, Any] | None:
    """Per user turn: seconds from the end of the user's speech to the agent starting to speak.

    This is what a caller feels: it includes Gemini's end-of-speech detection, tool calls and
    the model's time to first audio. `model_ttft` is the model's own time to first audio.
    """
    path = run_dir / "timing.jsonl"
    if not path.exists():
        return None
    events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    gaps = []
    pending_end = None
    for e in sorted(events, key=lambda e: e["t"]):
        if e["event"] == "user" and e["from"] == "speaking" and e["to"] != "speaking":
            pending_end = e["t"]
        elif e["event"] == "agent" and e["to"] == "speaking" and pending_end is not None:
            gaps.append(round(e["t"] - pending_end, 2))
            pending_end = None
    ttfts = [round(e["ttft"], 2) for e in events if e["event"] == "model" and e.get("ttft", -1) >= 0]

    def stats(xs: list[float]) -> dict[str, Any] | None:
        if not xs:
            return None
        xs_sorted = sorted(xs)
        return {"n": len(xs), "median": xs_sorted[len(xs) // 2], "max": xs_sorted[-1], "all": xs}

    return {"user_end_to_agent_speech_s": stats(gaps), "model_ttft_s": stats(ttfts)}
