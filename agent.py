"""Retail customer-service voice agent (τ²-bench retail domain) on LiveKit + Gemini Live.

Talk to it from your Mac (mic + speakers, no LiveKit server needed):

    TASK_ID=106 uv run agent.py console     # play the customer in task 106, graded at the end
    uv run agent.py console                 # free play, no grading
    uv run agent.py console --text          # type instead of speak (debugging)

Read the customer's brief first:  uv run task_sheet.py 106
Results land in runs/task_<id>/...; re-grade with:  uv run grade.py runs/task_106/<run>
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from livekit.agents import AgentServer, AgentSession, JobContext, cli
from livekit.agents.llm import ChatMessage
from google.genai import types as gtypes
from livekit.plugins import google

from retail.agent_tools import CheckedRetailAgent, RetailToolsAgent
from retail.env import RetailEnv, load_policy, load_tasks
from retail.recorder import RunRecorder

load_dotenv()
logger = logging.getLogger("retail-agent")

# Newest Live model that works on our key; fastest in our probe (≈0.6 s to first audio,
# ≈0.3 s to a tool call vs 2.2–2.8 s / 1.0 s for 2.5 native audio). Comparison model:
# GEMINI_LIVE_MODEL=gemini-3.1-flash-live-preview
DEFAULT_MODEL = "gemini-4-live"

# τ²'s agent system prompt, with the text-only line ("Always make sure you generate valid
# JSON only") replaced by one sentence saying this is a voice call in English, plus one
# voice-only addition: ask for the spelling when an email or name lookup fails.
SYSTEM_PROMPT = """<instructions>
You are a customer service agent that helps the user according to the <policy> provided below.
You are speaking with the user on a voice call. Speak only in English.
In each turn you can either:
- Send a message to the user.
- Make a tool call.
You cannot do both at the same time.

If a lookup by email or name fails, ask the user to spell it out letter by letter, then try again
using exactly the letters they spelled, even if another spelling is more common (for example
"Sofia" and "Sophia" sound the same).

Try to be helpful and always follow the policy.
</instructions>
<policy>
{policy}
</policy>"""

GREETING = "Hi! How can I help you today?"

server = AgentServer()


def build_llm(model: str, voice: str = "Puck") -> google.realtime.RealtimeModel:
    """The Live model as configured for this agent. The evals use the same function."""
    return google.realtime.RealtimeModel(
        model=model,
        voice=voice,
        language="en-US",
        temperature=float(os.environ.get("GEMINI_TEMPERATURE", "0.0")),
        # Transcribe the caller as English. Without this Gemini's input transcription
        # auto-detects the language and wrote Indian-accented English in Devanagari.
        input_audio_transcription=gtypes.AudioTranscriptionConfig(language_codes=["en-US"]),
        # τ²: the agent either calls a tool or talks, never both. 3.8 / 4 / live-1 default
        # to NON_BLOCKING tools, which lets the model keep talking while a tool runs.
        tool_behavior=gtypes.Behavior.BLOCKING,
    )


def build_instructions() -> str:
    return SYSTEM_PROMPT.format(policy=load_policy())


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    model = os.environ.get("GEMINI_LIVE_MODEL", DEFAULT_MODEL)
    voice = os.environ.get("GEMINI_VOICE", "Puck")
    task_id = os.environ.get("TASK_ID", "").strip() or None

    task = None
    if task_id is not None:
        tasks = load_tasks()
        if task_id not in tasks:
            raise SystemExit(f"Unknown TASK_ID {task_id!r}. Valid ids: 0..{len(tasks) - 1}")
        task = tasks[task_id]

    env = RetailEnv()  # fresh copy of the database for every call
    recorder = RunRecorder(task=task, model=model, voice=voice)
    logger.info("run dir: %s (task %s, model %s)", recorder.dir, task_id or "free play", model)

    session = AgentSession(llm=build_llm(model, voice))

    @session.on("conversation_item_added")
    def _on_item(ev) -> None:
        item = ev.item
        if isinstance(item, ChatMessage) and item.role in ("user", "assistant"):
            recorder.add_message(item.role, item.text_content or "", item.created_at)

    # Timing, for latency analysis: user speech end -> agent starts speaking, per turn.
    @session.on("user_state_changed")
    def _on_user_state(ev) -> None:
        recorder.add_timing({"event": "user", "from": ev.old_state, "to": ev.new_state,
                             "t": ev.speech_timestamp or ev.created_at})

    @session.on("agent_state_changed")
    def _on_agent_state(ev) -> None:
        recorder.add_timing({"event": "agent", "from": ev.old_state, "to": ev.new_state, "t": ev.created_at})

    @session.on("metrics_collected")
    def _on_metrics(ev) -> None:
        m = ev.metrics
        if getattr(m, "type", "") == "realtime_model_metrics":
            recorder.add_timing({"event": "model", "ttft": m.ttft, "duration": m.duration,
                                 "input_tokens": m.input_tokens, "output_tokens": m.output_tokens,
                                 "t": m.timestamp})

    async def _finish(reason: str = "") -> None:
        result = recorder.finalize()
        if result is not None:
            logger.info(
                "TASK %s reward=%s components=%s diagnostics=%s -> %s",
                result["task_id"], result["reward"], result["components"],
                result["diagnostics"], recorder.dir / "result.json",
            )
            logger.info("LATENCY %s", result.get("latency"))
            logger.info("add the NL-assertion judge with:  uv run grade.py %s", recorder.dir)

    ctx.add_shutdown_callback(_finish)

    # SAFETY_CHECK=0 gives τ²'s original tools (the baseline in the evals).
    checked = os.environ.get("SAFETY_CHECK", "1") != "0"
    agent = (CheckedRetailAgent if checked else RetailToolsAgent)(
        instructions=build_instructions(),
        env=env,
        on_call=recorder.add,
    )
    await session.start(agent=agent, room=ctx.room)
    # τ² opens every conversation with this agent line. A realtime model speaks in its own
    # voice (session.say would need a separate TTS), so ask the model to say it.
    await session.generate_reply(instructions=f"Greet the user with exactly: '{GREETING}'")


if __name__ == "__main__":
    cli.run_app(server)
