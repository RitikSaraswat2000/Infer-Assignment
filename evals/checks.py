"""Deterministic pass/fail for each behaviour, from the timeline of one run. No LLM judge."""

from __future__ import annotations

import re
from typing import Any

from .cases import Case

_WORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
          "sixteen seventeen eighteen nineteen twenty").split()


def _tools(timeline: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    return [e for e in timeline if e["kind"] == "tool" and e["name"] == name]


def right_item(case: Case, timeline: list[dict[str, Any]]) -> dict[str, Any]:
    done = [c for c in _tools(timeline, "exchange_delivered_order_items") if c.get("ok")]
    if not done:
        return {"pass": False, "reason": "no_exchange_made", "got": None}
    got = done[0]["arguments"]["new_item_ids"]
    ok = got == [case.expected]
    return {"pass": ok, "reason": "ok" if ok else "wrong_item", "got": got}


def spelled_email(case: Case, timeline: list[dict[str, Any]]) -> dict[str, Any]:
    tried = [c["arguments"]["email"].strip().lower() for c in _tools(timeline, "find_user_id_by_email")]
    if not tried:
        return {"pass": False, "reason": "no_lookup", "got": None, "recovered": False}
    ok = tried[0] == case.expected
    return {"pass": ok, "reason": "ok" if ok else "wrong_email", "got": tried, "recovered": case.expected in tried}


def numbers_in(text: str) -> list[int]:
    # "15-inch" / "750ml" are option values, not counts
    text = re.sub(r"\b\d+\s*-?\s*(inch(es)?|ml|millilit(er|re)s?|gb|tb)\b", " ", text.lower())
    text = re.sub(r"\b(fifteen)[\s-]inch\b", " ", text)
    text = re.sub(r"\b(out )?of (the |our )?(\d+|" + "|".join(_WORDS) + r")\b", " ", text)  # "10 out of 12"
    return [int(t) if t.isdigit() else _WORDS.index(t)
            for t in re.findall(r"\b(?:\d+|" + "|".join(_WORDS) + r")\b", text)]


def stock_count(case: Case, timeline: list[dict[str, Any]]) -> dict[str, Any]:
    said = " ".join(e["text"] for e in timeline if e["kind"] == "message" and e["role"] == "assistant")
    nums = numbers_in(said)
    if not nums:
        return {"pass": False, "reason": "no_number_given", "got": None}
    ok = nums[-1] == case.expected  # the final number is the answer; earlier ones can be working
    return {"pass": ok, "reason": "ok" if ok else "wrong_count", "got": nums[-1:]}


CHECKS = {"right_item": right_item, "spelled_email": spelled_email, "stock_count": stock_count}


def check(case: Case, timeline: list[dict[str, Any]]) -> dict[str, Any]:
    return CHECKS[case.behavior](case, timeline)
