# Design: retail voice agent and behaviour evals

The task: pick a τ-bench domain, run a LiveKit voice agent on some of its tasks, build evals for
three behaviours where the base model fails, and compare those behaviours with another model.

| Choice | Value |
|---|---|
| Domain | τ²-bench **retail** (114 tasks, 500 customers, 1,000 orders, 50 products) |
| Base model | `gemini-4-live` (speech-to-speech) |
| Comparison model | `gemini-3.1-flash-live-preview` |
| Framework | LiveKit Agents 1.9, console mode (no LiveKit server needed) |

## 1. System architecture

```mermaid
flowchart LR
    C["Caller<br/>(Mac mic + speakers)"] <-->|audio| S["LiveKit AgentSession<br/>agent.py"]
    S <-->|"audio + tool calls<br/>(WebSocket)"| G["Gemini Live<br/>listens, decides, speaks"]
    S -->|tool call| T["Tools<br/>retail/agent_tools.py"]
    T --> K{"Safety check:<br/>item matches the request?"}
    K -->|no| G2["Refused, nothing written.<br/>Model is told which item matches"]
    K -->|yes| E["RetailEnv<br/>retail/env.py<br/>fresh database per call"]
    S -->|messages, tool calls, timing| R["Recorder<br/>runs/..."]
    R --> J["Grader<br/>final database vs expected"]
```

| Part | File | Job |
|---|---|---|
| Agent | `agent.py` | Model settings, prompt, session, logging hooks |
| Tools | `retail/agent_tools.py` | The 16 τ² tools for LiveKit, plus the safety check |
| Domain | `retail/env.py` | Port of τ²'s retail logic, including its quirks, on an in-memory copy of `db.json` |
| Grader | `retail/grader.py` | τ²-style score for a whole call |
| Evals | `evals/` | Three focused behaviour evals and the model comparison |

There is no SQL and no vector database. Customers and orders are found by exact key in code. For
products, the tool returns every variant and **the model picks one**. That step has no rule in code
and is where the most serious failure happens (section 4, A).

## 2. Model architecture

Gemini Live is one speech-to-speech model: there is no separate speech-to-text, LLM and
text-to-speech chain. What we configure, in `build_llm()`:

| Setting | Value | Why |
|---|---|---|
| Tool behaviour | blocking | τ² lets the agent talk *or* call a tool. Newer Live models can talk while a tool runs. |
| Input transcription | `en-US` | Auto-detect wrote accented English in Devanagari. Only the log uses this text; the model hears the audio. |
| Temperature | 0 | Less variation between runs (not fully deterministic) |
| Turn detection | Gemini, server side | Default for this model |

**Prompt:** τ²'s system prompt and full retail policy (~1.5k tokens), with two voice additions: speak
English, and ask the caller to spell an email or name when a lookup fails.

**Why Gemini 4 Live.** We started on 2.5 native audio, the plugin's default, and it was slow. In a small
probe (2 runs each, text input, so excluding end-of-speech detection):

| Model | First audio | First tool call |
|---|---|---|
| 2.5 native audio | 2.2–2.8 s | 1.0–1.2 s |
| 3.1 flash live preview | 0.7–0.8 s | 0.6–0.7 s |
| **4 live** | **0.6 s** | **0.3 s** |

## 3. How a call flows

```mermaid
sequenceDiagram
    participant C as Caller
    participant G as Gemini Live
    participant T as Tools (code)
    C->>G: "Exchange my t-shirt, it's too big"
    G->>C: asks for email
    C->>G: spells the email
    G->>T: find_user_id_by_email, get_user_details, get_order_details
    T-->>G: customer and orders (exact match)
    G->>T: get_product_details("T-Shirt")
    T-->>G: all 12 variants as JSON
    C->>G: "One size smaller, black"
    Note over G: the model picks a variant
    G->>C: "Black XL, $4.20 more. Confirm?"
    C->>G: "Yes"
    G->>T: exchange(new_item_id, requested_options="color: black, size: XL")
    Note over T: does the ID match the options?
    T-->>G: done, or refused with the matching item
```

**Grading a call.** The agent's successful tool calls are replayed on a fresh database, the task's
expected actions on another, and the two must be identical. Tasks with natural-language assertions
can also be judged by Gemini 3.5 Flash through `grade.py`.

## 4. The three behaviours

Each came from a failure seen on a real call or in a live run, then became a repeatable eval.

| Behaviour | What we saw | Scenario | Pass (decided in code) |
|---|---|---|---|
| **A. Orders the right item** | Said "black XL", ordered the black **XXL** | 8 exchanges with relative requests ("one size smaller, black") | The item ID ordered is the one asked for |
| **B. Uses the spelled letters** | Caller spelled S-O-F-I-A, agent searched "sophia" | 8 callers say and spell their email, **as real audio** | The first lookup uses the right email |
| **C. Counts stock correctly** | Said 9 cotton t-shirts were in stock; there are 7 | 8 questions such as "how many t-shirt options are in stock?" | The number matches the database |

Design decisions:

- **Fixed customer lines, no LLM customer.** Both models hear exactly the same words, so differences
  come from the agent. The cost is that the customer can't react to unexpected questions.
- **No LLM judge.** All three are scored in code, and expected answers are computed from the database.
- **Text for A and C, audio for B.** With typed input, a wrong item can't be blamed on hearing. B is
  about hearing, so it uses recorded speech (macOS voices, two accents).
- **Four repetitions per case**, because the same call can pass once and fail the next time.
- **Dropped turns are not failures.** When the key's quota runs out, Gemini Live simply stops replying.
  Those runs are retried, then reported separately. 28 of the 96 planned `gemini-4-live` runs have no valid result for this reason.

## 5. Results

| Behaviour | `gemini-4-live` (base) | `gemini-3.1-flash-live-preview` |
|---|---|---|
| **A. Orders the right item** | **17/19 (89%)**: 2 wrong items ordered | **0/27 (0%)**: no exchange made |
| **B. Uses the spelled letters** (audio) | **17/28 (61%)** | **24/32 (75%)** |
| **C. Counts stock correctly** | **15/21 (71%)** | **24/24 (100%)** |

Eight scenarios per behaviour, up to 4 runs each, using τ²'s original tools (no safety check). The 95% intervals and
every case are in [evals/results/REPORT.md](../evals/results/REPORT.md); full transcripts are beside it.

- **A. The two models fail in different ways.** `gemini-4-live` finishes the exchange but sometimes sends the ID of
  a neighbouring item: it promised a Large white helmet for $213.86 and ordered the Small that costs
  $213.86. `gemini-3.1-flash` never reached the choice. After finding the account it kept asking the
  customer for the order ID, item IDs and card ID. The scripted customer never answers "I don't have
  those", so 0% shows the behaviour but overstates how often a real call would fail.
- **B. Similar on both.** The intervals overlap (42–76% and 58–87%), so this does not show that one is better. Both wrote
  "sophia" for Sofia Khan in all 4 runs. After a wrong first lookup, the right email was found within
  three tries in 5 of 11 runs (4 live) and 4 of 8 (3.1 flash).
- **C. The older model is better here.** The intervals only just touch (50–86% and 86–100%). `gemini-4-live`
  said 11 backpacks instead of 10 in all three valid runs.

**Which would we deploy?** `gemini-4-live`, with the safety check and counting done in code: it is the one that
finishes the task, and its errors on A and C are of a kind code can catch.

## 6. The safety check

τ²'s exchange tool receives only IDs, so code cannot notice that the model said XL and sent the XXL.
We added one argument to the two item-changing tools: the options the customer agreed to. Code compares
them with the item behind the ID. On a mismatch nothing is written, and the model is told what the item
really is, which one matches, and to get a new "yes".

- On by default in the agent. `SAFETY_CHECK=0` restores τ²'s original tools, which are the baseline in
  the evals.
- **Tested so far:** offline, the real failed call is refused and the right item goes through. One live call
  with it on scored 1.0, but the model chose the right item by itself. How much it improves the pass rate
  has not been measured, because the before/after run hit the API quota.
- It cannot catch a model that sends the wrong size in *both* places.
- It changes the tool contract, so scores with the check are not comparable with the τ² leaderboard.

## 7. Approaches considered

| Option | Decision |
|---|---|
| Airline or telecom | Airline has 50 tasks. Telecom has 2,285, but only 3 distinct customer problems. Retail has the most variety. |
| Vector database for policy or tasks | No. The policy is short enough to send whole, and retrieving tasks would hand the agent the answer key. |
| STT → LLM → TTS pipeline | Easier to debug and to swap parts, but adds latency and a second place to mishear. A good next comparison. |
| LLM-simulated customer (as τ² does) | Not used: a human plays the customer live, and fixed lines drive the evals. Scales less, but is repeatable. |
| Fuzzy email matching | No. The store has both Sofias and Sophias, so it could open the wrong person's account. |
| Fine-tuning on item IDs | No. It would memorise one catalogue. Checking in code is cheaper and exact. |

## 8. Limitations

- 19 to 32 valid runs per behaviour and model gives wide intervals. Read them before comparing models.
- This is not a full τ² benchmark run: live calls covered task 106, not all 114 tasks.
- Eval B uses synthetic voices and dictated digits; real callers vary more.
- Eval A types the customer's lines, so it measures the decision, not the whole voice path.
- Both models are from one provider.

## 9. Future improvements

1. **Measure the safety check** (`evals.run --checked`), with a customer who says they have no IDs.
2. **`find_item(product, options)` tool**, so code picks the variant and the model never copies an ID.
3. **Count and filter in code** for stock questions.
4. **Read the email back** letter by letter before the first lookup.
5. Run all 114 tasks with an LLM customer and report pass^k.
6. Compare with an STT → LLM → TTS pipeline and another provider.
7. Add noise, accents and interruptions to the audio cases.
8. Phone calls through LiveKit SIP (Twilio or Exotel), which needs a publicly reachable server.
