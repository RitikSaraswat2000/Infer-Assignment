"""The grader must accept every task's gold actions and reject doing nothing.

No API key or network needed: this checks the domain port and the DB comparison only.
"""

import pytest

from retail.env import WRITE_TOOLS, load_tasks
from retail.grader import grade

TASKS = load_tasks()


def _tool_events(actions):
    return [
        {"kind": "tool", "name": a["name"], "arguments": a["arguments"], "ok": True, "created_at": i}
        for i, a in enumerate(actions)
    ]


@pytest.mark.parametrize("task_id", sorted(TASKS, key=int))
def test_gold_actions_pass_db(task_id):
    task = TASKS[task_id]
    result = grade(task, _tool_events(task["evaluation_criteria"]["actions"]), judge=False)
    assert result["db"]["pass"], result["db"]


# Task 105's gold exchange is rejected by the tools (gift card balance too low), so the
# correct outcome is an unchanged database and an empty run passes too.
WRITE_TASKS = [
    tid for tid, t in TASKS.items()
    if tid != "105" and any(a["name"] in WRITE_TOOLS for a in t["evaluation_criteria"]["actions"])
]


@pytest.mark.parametrize("task_id", sorted(WRITE_TASKS, key=int))
def test_doing_nothing_fails_write_tasks(task_id):
    assert not grade(TASKS[task_id], [], judge=False)["db"]["pass"]


def test_confirmation_heuristic():
    timeline = [
        {"kind": "message", "role": "assistant", "text": "Shall I cancel #W1?", "created_at": 1},
        {"kind": "message", "role": "user", "text": "Yes please", "created_at": 2},
        {"kind": "tool", "name": "cancel_pending_order", "arguments": {"order_id": "#W1"}, "ok": True, "created_at": 3},
        {"kind": "tool", "name": "cancel_pending_order", "arguments": {"order_id": "#W2"}, "ok": True, "created_at": 4},
    ]
    task = TASKS["113"]
    diag = grade(task, timeline, judge=False)["diagnostics"]
    assert diag["writes_without_confirmation_heuristic"] == ["cancel_pending_order"]
