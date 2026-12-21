"""Grade one conversation against a τ²-bench retail task.

Reward follows τ²: the components listed in the task's `reward_basis` are multiplied
(retail uses DB and, for most tasks, NL_ASSERTION).

- DB: replay the agent's successful tool calls on a fresh database, replay the task's gold
  actions on another fresh database, and require the two to be identical.
- NL_ASSERTION: an LLM judge checks each natural-language assertion against the transcript.
  Optional (needs GOOGLE_API_KEY); when skipped the reward is reported as DB-only.
- communicate_info: reported for information, as in τ² it is not part of the retail reward.

Diagnostics are not part of the reward. They flag the behaviours we expect to build evals
for (authentication first, confirmation before writes, one write per order...) so that
failure analysis can start from them.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from .env import WRITE_TOOLS, RetailEnv, ToolFailure

AUTH_TOOLS = {"find_user_id_by_email", "find_user_id_by_name_zip"}
CONFIRM_RE = re.compile(
    r"\b(yes|yeah|yep|yup|sure|correct|confirm(ed)?|go ahead|proceed|please do|do it|that's right|ok(ay)?)\b",
    re.IGNORECASE,
)


def replay(calls: list[dict[str, Any]]) -> RetailEnv:
    """A fresh env with every call applied. Failed calls fail again and change nothing."""
    env = RetailEnv()
    for c in calls:
        try:
            env.call(c["name"], **c.get("arguments", {}))
        except (ToolFailure, TypeError):
            pass
    return env


def _db_diff(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    """Human-readable list of orders/users whose final state differs."""
    out = []
    for table in ("orders", "users", "products"):
        for key in sorted(set(expected[table]) | set(actual[table])):
            if expected[table].get(key) != actual[table].get(key):
                out.append(f"{table}/{key}")
    return out


def check_db(task: dict[str, Any], calls: list[dict[str, Any]]) -> dict[str, Any]:
    gold = [{"name": a["name"], "arguments": a["arguments"]} for a in task["evaluation_criteria"]["actions"]]
    expected = replay(gold).db
    actual = replay([c for c in calls if c.get("ok")]).db
    diff = _db_diff(expected, actual)
    return {"pass": not diff, "differs": diff}


def check_communicate(task: dict[str, Any], agent_texts: list[str]) -> dict[str, Any]:
    infos = task["evaluation_criteria"].get("communicate_info") or []
    said = [t.lower().replace(",", "") for t in agent_texts]
    results = {info: any(info.lower() in t for t in said) for info in infos}
    return {"pass": all(results.values()), "items": results}


def check_nl_assertions(task: dict[str, Any], timeline: list[dict[str, Any]], judge: bool = True) -> dict[str, Any]:
    assertions = task["evaluation_criteria"].get("nl_assertions") or []
    if not assertions:
        return {"pass": True, "items": {}}
    if not judge or os.environ.get("GRADER_JUDGE", "1") == "0" or not os.environ.get("GOOGLE_API_KEY"):
        return {"pass": None, "skipped": "judge not run (run grade.py to add it)", "items": {}}

    from google import genai
    from google.genai import types

    transcript = "\n".join(_timeline_line(e) for e in timeline)
    prompt = (
        "You are grading a customer-service conversation between a retail AGENT and a USER.\n"
        "For each assertion, decide whether the conversation satisfies it. Judge only from the "
        "transcript and tool calls shown. Answer JSON: "
        '{"results": [{"assertion": str, "met": bool, "reason": str}]}\n\n'
        f"TRANSCRIPT:\n{transcript}\n\nASSERTIONS:\n" + "\n".join(f"- {a}" for a in assertions)
    )
    try:
        client = genai.Client()  # keep a reference: the client closes its HTTP pool when collected
        resp = client.models.generate_content(
            model=os.environ.get("JUDGE_MODEL", "gemini-3.5-flash"),
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
        )
        data = json.loads(resp.text)
    except Exception as e:  # never lose a run because the judge failed; re-grade later
        return {"pass": None, "skipped": f"judge error: {e}"[:500], "items": {}}
    items = {r["assertion"]: {"met": bool(r["met"]), "reason": r.get("reason", "")} for r in data["results"]}
    return {"pass": all(v["met"] for v in items.values()) and len(items) >= len(assertions), "items": items}


def diagnostics(timeline: list[dict[str, Any]]) -> dict[str, Any]:
    calls = [e for e in timeline if e["kind"] == "tool"]
    first_lookup = next((c for c in calls if c["name"] not in {"calculate", "transfer_to_human_agents"}), None)
    authenticated_first = first_lookup is None or first_lookup["name"] in AUTH_TOOLS

    unconfirmed_writes = []
    last_user = ""
    for e in timeline:
        if e["kind"] == "message" and e["role"] == "user":
            last_user = e["text"]
        elif e["kind"] == "message" and e["role"] == "assistant":
            pass
        elif e["kind"] == "tool" and e["name"] in WRITE_TOOLS and e.get("ok"):  # refused calls change nothing
            if not CONFIRM_RE.search(last_user):
                unconfirmed_writes.append(e["name"])
            last_user = ""  # a confirmation covers one write

    writes_per_order: dict[str, int] = {}
    for c in calls:
        if c["name"] in WRITE_TOOLS and c.get("ok") and "order_id" in c["arguments"]:
            oid = c["arguments"]["order_id"]
            writes_per_order[oid] = writes_per_order.get(oid, 0) + 1

    return {
        "tool_calls": len(calls),
        "failed_tool_calls": [f'{c["name"]}: {c.get("error")}' for c in calls if not c.get("ok")],
        "authenticated_first": authenticated_first,
        "writes_without_confirmation_heuristic": unconfirmed_writes,
        "orders_written_more_than_once": [o for o, n in writes_per_order.items() if n > 1],
        "transferred_to_human": any(c["name"] == "transfer_to_human_agents" for c in calls),
    }


def grade(task: dict[str, Any], timeline: list[dict[str, Any]], judge: bool = True) -> dict[str, Any]:
    calls = [e for e in timeline if e["kind"] == "tool"]
    agent_texts = [e["text"] for e in timeline if e["kind"] == "message" and e["role"] == "assistant"]
    basis = task["evaluation_criteria"].get("reward_basis") or ["DB"]

    db = check_db(task, calls)
    nl = check_nl_assertions(task, timeline, judge) if "NL_ASSERTION" in basis else None
    components = {"DB": db["pass"]}
    if nl is not None:
        components["NL_ASSERTION"] = nl["pass"]
    known = [v for v in components.values() if v is not None]
    reward = 1.0 if known and all(known) else 0.0

    return {
        "task_id": task["id"],
        "reward": reward,
        "reward_note": None if None not in components.values() else "NL assertions skipped: reward is DB-only",
        "components": components,
        "db": db,
        "nl_assertions": nl,
        "communicate_info": check_communicate(task, agent_texts),
        "expected_actions": task["evaluation_criteria"]["actions"],
        "diagnostics": diagnostics(timeline),
    }


def _timeline_line(e: dict[str, Any]) -> str:
    if e["kind"] == "message":
        return f'{e["role"].upper()}: {e["text"]}'
    status = "ok" if e.get("ok") else f'ERROR {e.get("error")}'
    return f'TOOL CALL {e["name"]}({json.dumps(e["arguments"])}) -> {status}'
