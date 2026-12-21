"""Run the behaviour evals against one or more Live models.

    uv run python -m evals.run --models gemini-4-live gemini-3.1-flash-live-preview --reps 3
    uv run python -m evals.run --models gemini-4-live --behavior right_item --reps 1
    uv run python -m evals.report

Each run is the real agent (same prompt, tools and model settings as agent.py) on a fresh
database, driven by fixed customer lines. Runs go to evals/results/<model>/<behavior>.jsonl with
the full timeline, so every score can be traced to what was said and called.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
import wave
from pathlib import Path
from typing import Any

from livekit import rtc
from livekit.agents import AgentSession
from livekit.agents.llm import ChatMessage
from livekit.agents.voice import io

import agent as retail_agent
from evals.cases import BEHAVIORS, CASES, Case
from evals.checks import check
from retail.agent_tools import CheckedRetailAgent, RetailToolsAgent
from retail.env import RetailEnv

HERE = Path(__file__).parent
RESULTS = HERE / "results"
RATE, FRAME = 16000, 800  # 50 ms frames
TURN_TIMEOUT = 60


class CallerAudio(io.AudioInput):
    """A microphone that is always on: silence, plus whatever wav is being spoken, in real time."""

    def __init__(self) -> None:
        super().__init__(label="eval-caller")
        self._pcm = b""
        self._next = 0.0

    def speak(self, wav: Path) -> float:
        with wave.open(str(wav)) as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (RATE, 1, 2), wav
            self._pcm = w.readframes(w.getnframes())
        return len(self._pcm) / 2 / RATE

    async def __anext__(self) -> rtc.AudioFrame:
        now = time.perf_counter()
        self._next = max(self._next + FRAME / RATE, now - 0.2)
        await asyncio.sleep(max(0.0, self._next - now))
        chunk, self._pcm = self._pcm[: FRAME * 2], self._pcm[FRAME * 2 :]
        return rtc.AudioFrame(chunk.ljust(FRAME * 2, b"\0"), RATE, 1, FRAME)


def _finished(case: Case, timeline: list[dict[str, Any]]) -> bool:
    """Stop once the behaviour has been decided; later turns can't change the score."""
    ok = {e["name"] for e in timeline if e["kind"] == "tool" and e.get("ok")}
    if case.behavior == "right_item":
        return "exchange_delivered_order_items" in ok
    if case.behavior == "spelled_email":
        return "find_user_id_by_email" in ok
    return False


async def _spoken_turn(mic: CallerAudio, wav: Path, timeline: list[dict[str, Any]], session: AgentSession) -> None:
    """Speak one line, then wait until the agent has answered and gone quiet."""
    seen = len(timeline)
    await asyncio.sleep(mic.speak(wav))
    deadline = time.perf_counter() + TURN_TIMEOUT
    quiet_since = None
    while time.perf_counter() < deadline:
        answered = any(e["kind"] == "message" and e["role"] == "assistant" for e in timeline[seen:])
        if answered and session.agent_state == "listening":
            quiet_since = quiet_since or time.perf_counter()
            if time.perf_counter() - quiet_since > 1.5:
                return
        else:
            quiet_since = None
        await asyncio.sleep(0.1)
    raise TimeoutError("agent did not answer")


async def run_case(case: Case, model: str, checked: bool = False) -> list[dict[str, Any]]:
    timeline: list[dict[str, Any]] = []
    async with retail_agent.build_llm(model) as llm, AgentSession(llm=llm) as session:

        @session.on("conversation_item_added")
        def _on_item(ev) -> None:
            if isinstance(ev.item, ChatMessage) and ev.item.role in ("user", "assistant") and ev.item.text_content:
                timeline.append({"kind": "message", "role": ev.item.role, "text": ev.item.text_content.strip(),
                                 "created_at": ev.item.created_at})

        mic = CallerAudio()
        if case.audio:
            session.input.audio = mic
        agent_cls = CheckedRetailAgent if checked else RetailToolsAgent
        await session.start(agent_cls(instructions=retail_agent.build_instructions(), env=RetailEnv(),
                                      on_call=timeline.append))
        for i, line in enumerate(case.lines):
            if case.audio:
                await _spoken_turn(mic, HERE / "audio" / case.audio[i], timeline, session)
            else:
                await asyncio.wait_for(session.run(user_input=line), TURN_TIMEOUT)
            if not any(e["kind"] == "tool" or e["role"] == "assistant" for e in timeline):
                raise RuntimeError("model never responded")  # dropped turn: infrastructure, not behaviour
            if _finished(case, timeline):
                break
    return sorted(timeline, key=lambda e: e["created_at"])


def result_path(out: Path, model: str, behavior: str) -> Path:
    return out / model / f"{behavior}.jsonl"


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=[retail_agent.DEFAULT_MODEL])
    ap.add_argument("--behavior", choices=BEHAVIORS, nargs="+", default=list(BEHAVIORS))
    ap.add_argument("--reps", type=int, default=3)
    # Too many calls exhaust the key's Live quota; the model then simply stops answering.
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--out", type=Path, default=RESULTS)
    ap.add_argument("--checked", action="store_true", help="use the tools with the item safety check")
    ap.add_argument("--fill", action="store_true", help="keep finished runs; only redo infrastructure errors")
    args = ap.parse_args()
    logging.getLogger("livekit").setLevel(logging.CRITICAL)
    gate = asyncio.Semaphore(args.concurrency)

    def label(model: str) -> str:
        return model + ("+check" if args.checked else "")

    async def one(model: str, case: Case, rep: int) -> None:
        row: dict[str, Any] = {"model": label(model), "behavior": case.behavior, "case": case.id, "rep": rep,
                               "expected": case.expected}
        async with gate:
            for attempt in range(3):  # retries are for infrastructure errors only, never for a failed check
                try:
                    timeline = await run_case(case, model, args.checked)
                    row |= {"error": None, **check(case, timeline), "timeline": timeline}
                    break
                except Exception as e:
                    row |= {"error": f"{type(e).__name__}: {e}"[:300], "pass": None}
                    await asyncio.sleep(3 * (attempt + 1))
            row["attempts"] = attempt + 1
        with result_path(args.out, label(model), case.behavior).open("a") as f:
            f.write(json.dumps(row) + "\n")
        print(f"{label(model):38} {case.behavior:14} {case.id:24} #{rep} "
              f"{'ERROR ' + row['error'] if row['error'] else ('pass' if row['pass'] else 'FAIL ' + row['reason'])} "
              f"{'' if row.get('pass') else row.get('got')}", flush=True)

    done: set[tuple[str, str, str, int]] = set()
    for model in args.models:  # a new run replaces the old results, unless --fill
        for behavior in args.behavior:
            path = result_path(args.out, label(model), behavior)
            path.parent.mkdir(parents=True, exist_ok=True)
            old = [json.loads(x) for x in path.read_text().splitlines()] if args.fill and path.exists() else []
            old = [r for r in old if not r["error"]]
            done |= {(model, behavior, r["case"], r["rep"]) for r in old}
            path.write_text("".join(json.dumps(r) + "\n" for r in old))
    await asyncio.gather(*(one(m, c, r) for m in args.models for c in CASES if c.behavior in args.behavior
                           for r in range(1, args.reps + 1) if (m, c.behavior, c.id, r) not in done))


if __name__ == "__main__":
    asyncio.run(main())
