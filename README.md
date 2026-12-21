# Retail voice agent and behaviour evals (τ-bench + LiveKit + Gemini Live)

A voice agent that handles customer-service calls for an online store: exchanges, returns,
cancellations, address changes. It runs on [LiveKit Agents](https://docs.livekit.io/agents/) with
Gemini Live, on the **retail** domain of [τ²-bench](https://github.com/sierra-research/tau2-bench).

You can **talk to it from your terminal** and get each call scored, or **run the evals** that compare
two models on three behaviours where the base model fails.

- **Design, trade-offs and results in depth:** [docs/DESIGN.md](docs/DESIGN.md)
- **Ready-made call scripts:** [TESTING.md](TESTING.md)
- **All eval numbers, case by case:** [evals/results/REPORT.md](evals/results/REPORT.md)

## Results

| Behaviour | `gemini-4-live` (base) | `gemini-3.1-flash-live-preview` |
|---|---|---|
| **A. Orders the right item** | **17/19 (89%)**: 2 wrong items ordered | **0/27 (0%)**: no exchange made |
| **B. Uses the spelled letters** (audio) | **17/28 (61%)** | **24/32 (75%)** |
| **C. Counts stock correctly** | **15/21 (71%)** | **24/24 (100%)** |

Each is 8 scenarios, up to 4 runs each, without the safety check. Totals differ because runs cut off by the API are
left out rather than counted as failures.

- **The base model completes the job but gets details wrong.** It said "size Large" and ordered a Small, and
  reported 11 backpacks in stock instead of 10.
- **The comparison model is accurate but gets stuck.** It kept asking the customer for order and item IDs it
  could have looked up. The scripted customer never says "I don't have those", which makes 0% harsher
  than a real call.
- **Both struggle with "Sofia"**, writing "Sophia" for one caller in every run even though she spelled it.

## Quick start

Tested on macOS (Apple silicon). You need a microphone, speakers or headphones, and:

1. **[uv](https://docs.astral.sh/uv/getting-started/installation/)**, which also installs Python 3.12:
   `curl -LsSf https://astral.sh/uv/install.sh | sh`
2. **A Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey), with access to the
   Live models. Usage limits and any charges are those of your own key.

No LiveKit account or server is needed.

```bash
git clone https://github.com/RitikSaraswat2000/Infer-Assignment.git
cd Infer-Assignment
uv sync                       # install everything
cp .env.example .env          # then open .env and set GOOGLE_API_KEY=your-key
uv run pytest -q              # offline check, no key needed; everything should pass
```

## Make your first call

You play the customer, Sofia Thomas, who wants to exchange a t-shirt.

```bash
TASK_ID=106 uv run agent.py console
```

macOS asks for microphone access the first time: allow it, then run the command again.

| The agent | You say |
|---|---|
| Hi! How can I help you today? | I need to exchange a t-shirt, it's too big. |
| Asks for your email | Sofia dot Thomas three zero six nine at example dot com |
| *If it isn't found*, asks you to spell it | S, O, **F as in Frank**, I, A, dot, T, H, O, M, A, S, three zero six nine, at example dot com |
| Finds the red XXL t-shirt | One size smaller, in cotton, black. |
| Black XL, $51.05, $4.20 more. Confirm? | Yes, go ahead. |

Press **Ctrl+C** to end the call. The last lines show the score:

```
TASK 106 reward=1.0 components={'DB': True, ...}
LATENCY {'user_end_to_agent_speech_s': {'median': ..., ...}}
```

`reward=1.0` means the database ended up exactly as the task expects. `0.0` means it didn't, even if
the call sounded fine. Each call is saved under `runs/`.

### Other calls

```bash
uv run task_sheet.py --list         # all 114 tasks
uv run task_sheet.py 24             # your brief as the customer (answers hidden)
TASK_ID=24 uv run agent.py console  # make the call
uv run task_sheet.py 24 --answers   # afterwards: what the agent should have done
uv run grade.py --all               # table of all your calls, with the LLM judge added
uv run agent.py console             # free conversation, not scored
```

## Run the evals

These need only the API key: the customer's lines are fixed, and audio is included in the repo.

```bash
# quick look: one behaviour, one repetition
uv run python -m evals.run --models gemini-4-live --behavior stock_count --reps 1 --out /tmp/evals

# full comparison, as reported above (replaces evals/results)
./evals/all.sh
```

| Eval | Question it answers |
|---|---|
| `right_item` | Is the item it orders the one the customer asked for? |
| `spelled_email` | When the caller spells an email aloud, does it use those letters? |
| `stock_count` | Does it count what is in stock correctly? |

**The full comparison makes 192 live calls and can exhaust your key's Gemini quota.** The sign is many
`ERROR ... never responded` lines. Stop, wait a minute or more, then use a lower `--concurrency` and `--fill`, which redoes
only the failed runs. Don't run it just before a demo.

## Architecture

```mermaid
flowchart LR
    C["Caller<br/>(mic + speakers)"] <-->|audio| S["LiveKit AgentSession"]
    S <-->|audio + tool calls| G["Gemini Live<br/>listens, decides, speaks"]
    S -->|tool call| T["16 retail tools<br/>+ item safety check"]
    T --> E["Retail database<br/>fresh copy per call"]
    S --> R["Recorder → grader"]
```

| Path | What it is |
|---|---|
| `agent.py` | The agent: model settings, prompt, session |
| `retail/` | Tools, safety check, store logic, recorder, grader |
| `evals/` | Behaviour evals: `cases.py`, `checks.py`, `run.py`, `report.py`, audio, results |
| `task_sheet.py`, `grade.py` | Customer briefs; scoring of saved calls |
| `data/retail/` | Database, tasks and policy from τ²-bench |
| `tests/` | Offline tests |

**Models.** `gemini-4-live` is the base model and `gemini-3.1-flash-live-preview` the comparison. Each is a
single speech-to-speech model, so there is no separate transcription or voice step.

**Safety check.** The model can say "XL" and send the ID of the XXL. Before changing an item, the code
compares the ID with the options the customer agreed to and refuses a mismatch.

## Settings

Put these in `.env` or in front of a command.

| Variable | Default | Purpose |
|---|---|---|
| `GOOGLE_API_KEY` | – | Required |
| `TASK_ID` | none | τ² task to play and score |
| `GEMINI_LIVE_MODEL` | `gemini-4-live` | Model the agent uses |
| `GEMINI_VOICE` | `Puck` | Agent's voice |
| `SAFETY_CHECK` | `1` | `0` uses τ²'s original tools |
| `JUDGE_MODEL` | `gemini-3.5-flash` | Judge used by `grade.py` |

## Troubleshooting

| Problem | Fix |
|---|---|
| Agent can't hear you | System Settings → Privacy & Security → Microphone, allow your terminal. Then check `uv run agent.py console --list-devices` and pass `--input-device <id>`. |
| Agent interrupts itself | Use headphones, so the mic doesn't pick up its voice. |
| `API key not valid` | Check `GOOGLE_API_KEY` in `.env`, with no quotes or spaces. |
| "User not found" for a correct email | Spell the name; "Sofia" and "Sophia" sound the same. |
| `Event loop is closed` after Ctrl+C | Harmless: the mic sent one more frame while closing. |

## Write-up in brief

- **Approach:** port τ²'s retail tools and scoring, test by voice, turn the failures into three repeatable
  evals, then compare two models.
- **Main trade-off:** fixed customer lines and scoring in code make results repeatable and easy to check,
  but the customer can't improvise.
- **Next:** let code pick the item from the requested options, run all 114 tasks, and compare with a
  speech-to-text → LLM → text-to-speech pipeline.

Details are in the [design doc](docs/DESIGN.md).

## Credits

Retail data, policy, tasks and tool logic come from τ²-bench by Sierra Research (MIT licence).
