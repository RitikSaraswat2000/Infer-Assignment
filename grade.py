"""(Re-)grade saved runs and summarise them.

    uv run grade.py runs/task_106/<run_dir>     # grade one run (rewrites its result.json)
    uv run grade.py --all                       # grade every run that has a task, print a table
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from retail.env import load_tasks
from retail.grader import grade
from retail.recorder import RUNS_DIR, latency_summary, load_timeline


def grade_dir(run_dir: Path) -> dict | None:
    meta = json.loads((run_dir / "meta.json").read_text())
    if meta.get("task_id") is None:
        return None
    result = grade(load_tasks()[meta["task_id"]], load_timeline(run_dir))
    result["latency"] = latency_summary(run_dir)
    (run_dir / "result.json").write_text(json.dumps(result, indent=2))
    return {**result, "model": meta["model"], "run": run_dir.name}


def main() -> None:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", nargs="?", type=Path)
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()

    dirs = sorted(p.parent for p in RUNS_DIR.glob("task_*/*/meta.json")) if args.all else [args.run_dir]
    if not dirs or dirs == [None]:
        ap.error("give a run directory or --all")
    for d in dirs:
        r = grade_dir(d)
        if r is None:
            continue
        diag = r["diagnostics"]
        print(
            f"task {r['task_id']:>4} | {r['model'][:40]:<40} | reward {r['reward']:.0f} "
            f"| DB {'ok' if r['components']['DB'] else 'FAIL'} "
            f"| NL {r['components'].get('NL_ASSERTION', '-')} "
            f"| auth-first {diag['authenticated_first']} "
            f"| unconfirmed writes {diag['writes_without_confirmation_heuristic'] or '-'}"
        )
        lat = (r.get("latency") or {}).get("user_end_to_agent_speech_s")
        if lat:
            print(f"      latency (user stops -> agent speaks): median {lat['median']}s, max {lat['max']}s over {lat['n']} turns")
        if not r["db"]["pass"]:
            print(f"      differs: {', '.join(r['db']['differs'])}")


if __name__ == "__main__":
    main()
