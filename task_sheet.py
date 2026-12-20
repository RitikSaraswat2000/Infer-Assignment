"""Print the customer's brief for a τ²-bench retail task, for a human to play the customer.

    uv run task_sheet.py 106        # one task
    uv run task_sheet.py --list     # one line per task, to pick from

It shows only what the customer knows. The expected actions (the answer key) are hidden
unless you pass --answers, which you should do only after the call.
"""

from __future__ import annotations

import argparse
import json
import textwrap

from retail.env import load_tasks


def wrap(text: str) -> str:
    return textwrap.fill(" ".join(text.split()), width=88, subsequent_indent="    ")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("task_id", nargs="?")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--answers", action="store_true", help="also print the expected actions")
    args = ap.parse_args()
    tasks = load_tasks()

    if args.list or args.task_id is None:
        for tid, t in tasks.items():
            reason = " ".join(t["user_scenario"]["instructions"]["reason_for_call"].split())
            print(f"{tid:>4}  {reason[:110]}")
        return

    t = tasks[args.task_id]
    ins = t["user_scenario"]["instructions"]
    print(f"=== Retail task {t['id']}: you are the CUSTOMER ===\n")
    print("WHO YOU ARE / WHAT YOU KNOW\n  " + wrap(ins.get("known_info") or "") + "\n")
    print("WHY YOU ARE CALLING\n  " + wrap(ins.get("reason_for_call") or "") + "\n")
    if (ins.get("unknown_info") or "").strip(" ."):
        print("WHAT YOU DON'T KNOW\n  " + wrap(ins["unknown_info"]) + "\n")
    if ins.get("task_instructions"):
        print("HOW TO BEHAVE\n  " + wrap(ins["task_instructions"]) + "\n")
    print(
        "RULES\n"
        "  - Speak in English. Reveal details only when the agent asks, as a real caller would.\n"
        "  - Don't make up details that aren't on this sheet.\n"
        "  - When you are done (or the agent transfers you), press Ctrl+C to end and grade.\n"
        f"\nStart:  TASK_ID={t['id']} uv run agent.py console"
    )
    if args.answers:
        print("\nEXPECTED ACTIONS (answer key)")
        for a in t["evaluation_criteria"]["actions"]:
            print(f"  {a['name']}({json.dumps(a['arguments'])})")
        for a in t["evaluation_criteria"].get("nl_assertions") or []:
            print(f"  assert: {a}")


if __name__ == "__main__":
    main()
