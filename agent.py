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
from livekit.plugins import google

from retail.agent_tools import RetailToolsAgent
from retail.env import RetailEnv, load_policy, load_tasks
from retail.recorder import RunRecorder

load_dotenv()
logger = logging.getLogger("retail-agent")

DEFAULT_MODEL = "gemini-2.5-flash-native-audio-preview-12-2025"

# τ²'s agent system prompt, with the text-only line ("Always make sure you generate valid
# JSON only") replaced by one sentence saying this is a voice call in English.
SYSTEM_PROMPT = """<instructions>
You are a customer service agent that helps the user according to the <policy> provided below.
You are speaking with the user on a voice call. Speak only in English.
In each turn you can either:
- Send a message to the user.
- Make a tool call.
You cannot do both at the same time.

Try to be helpful and always follow the policy.
</instructions>
<policy>
{policy}
</policy>"""

GREETING = "Hi! How can I help you today?"

server = AgentServer()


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

    session = AgentSession(
        llm=google.realtime.RealtimeModel(
            model=model,
            voice=voice,
            language="en-US",
            temperature=float(os.environ.get("GEMINI_TEMPERATURE", "0.0")),
        ),
    )

    @session.on("conversation_item_added")
    def _on_item(ev) -> None:
        item = ev.item
        if isinstance(item, ChatMessage) and item.role in ("user", "assistant"):
            recorder.add_message(item.role, item.text_content or "", item.created_at)

    async def _finish(reason: str = "") -> None:
        result = recorder.finalize()
        if result is not None:
            logger.info(
                "TASK %s reward=%s components=%s diagnostics=%s -> %s",
                result["task_id"], result["reward"], result["components"],
                result["diagnostics"], recorder.dir / "result.json",
            )
            logger.info("add the NL-assertion judge with:  uv run grade.py %s", recorder.dir)

    ctx.add_shutdown_callback(_finish)

    agent = RetailToolsAgent(
        instructions=SYSTEM_PROMPT.format(policy=load_policy()),
        env=env,
        on_call=recorder.add,
    )
    await session.start(agent=agent, room=ctx.room)
    # τ² opens every conversation with this agent line. A realtime model speaks in its own
    # voice (session.say would need a separate TTS), so ask the model to say it.
    await session.generate_reply(instructions=f"Greet the user with exactly: '{GREETING}'")

if __name__ == "__main__":
    cli.run_app(server)
