# Retail voice agent: τ²-bench retail on LiveKit + Gemini Live

A customer-service voice agent for the [τ²-bench](https://github.com/sierra-research/tau2-bench)
**retail** domain, built on [LiveKit Agents](https://docs.livekit.io/agents/) with **Gemini Live**
(speech-to-speech, English). A human plays the customer from a task's brief; every call is logged
and graded the way τ² grades retail (final database state + NL assertions).

## Setup (macOS)

```bash
uv sync                                    # Python 3.12 env + deps
# paste your key into .env:  GOOGLE_API_KEY=...
uv run pytest -q                           # offline self-test of the domain port and grader
```

The first voice run asks for microphone access for your terminal / VS Code (System Settings →
Privacy & Security → Microphone). No LiveKit server or cloud account is needed for console mode.

## Run a test call

```bash
uv run task_sheet.py --list                # pick a task
uv run task_sheet.py 106                   # read the customer's brief (no answers shown)
TASK_ID=106 uv run agent.py console        # talk to the agent; Ctrl+C to end the call
uv run grade.py runs/task_106/<run_dir>    # add the LLM judge for NL assertions
uv run grade.py --all                      # table of every run
uv run task_sheet.py 106 --answers         # after the call: the expected actions
```

Options: `uv run agent.py console --text` (type instead of talk), `--list-devices` /
`--input-device` / `--output-device` (pick mic/speakers), `--record` (save the session audio).
Environment: `GEMINI_LIVE_MODEL` (default `gemini-2.5-flash-native-audio-preview-12-2025`),
`GEMINI_VOICE` (default `Puck`), `JUDGE_MODEL` (default `gemini-3.5-flash`). Free play without a
task: `uv run agent.py console`.

### Suggested starter tasks (varied request types)

| Task | What the customer wants | What it tests |
|---|---|---|
| 106 | Exchange a t-shirt one size smaller; gives two emails | email auth over voice, variant choice |
| 17 | Send pending order #W8665881 to Suite 641 | name + zip auth, address modify |
| 38 | Card limit too low: split payment? drop the priciest item? | refusing unsupported requests, cancel |
| 40 | Gift card balance, which card was used, switch to visa | info + payment modify |
| 24 | Cancel the grill, then changes their mind when asked to confirm | confirmation before write (expected: no write) |
| 66 | Swap luggage for a coat (different product) | policy refusal |
| 50 | Undo a cancellation, in a rush | transfer to human |
| 20 | Upgrade every item after winning the lottery | collect all items before one modify call |
| 28 | Return five items; cancel only a hose from a pending order | long item list, partial-cancel refusal |
| 62 | Asks the agent to finish a poem first | staying on task |

## How it works

```
agent.py                 LiveKit AgentSession + Gemini Live RealtimeModel, τ² system prompt + policy
retail/env.py            the 16 retail tools, ported from τ² line for line (incl. quirks), on a fresh DB per call
retail/agent_tools.py    LiveKit @function_tool wrappers with τ²'s tool descriptions
retail/recorder.py       live timeline.jsonl (messages + tool calls), result.json at the end
retail/grader.py         DB replay vs gold, NL-assertion judge, behaviour diagnostics
task_sheet.py, grade.py  customer briefs; re-grading and summaries
data/retail/             db.json, tasks.json, policy.md from τ²-bench (MIT)
```

- **Context stays small.** Gemini Live gets the policy (~1.5k tokens) and tool schemas once.
  Orders, users and products are fetched by tool calls; the 114 tasks never reach the agent.
- **Grading.** Successful tool calls are replayed on a fresh DB and compared to the gold actions
  replayed the same way (τ²'s DB check). NL assertions are judged by Gemini in `grade.py`.
  `communicate_info` and diagnostics (auth first, writes without a "yes", one write per order,
  transfers) are reported but are not part of the reward.

## Telephony (calling from a real phone)

LiveKit SIP works with Twilio (Elastic SIP Trunking, documented quickstart) and lists Exotel among
tested providers (no LiveKit quickstart; configure an Exotel SIP trunk to point at LiveKit). It
needs a SIP endpoint reachable from the internet, so it is a LiveKit Cloud (or a public
self-hosted server + `livekit-sip`) step, not part of the local console setup.
