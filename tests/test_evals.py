"""Offline checks of the behaviour evals: scenarios are solvable, checks score correctly."""

from pathlib import Path

import pytest

from evals.cases import CASES, RIGHT_ITEM, SPELLED_EMAIL, STOCK_COUNT
from evals.checks import check, numbers_in
from retail.env import RetailEnv


def tool(name, ok=True, **arguments):
    return {"kind": "tool", "name": name, "arguments": arguments, "ok": ok, "created_at": 0}


def said(text):
    return {"kind": "message", "role": "assistant", "text": text, "created_at": 0}


def test_ids_unique():
    assert len({(c.behavior, c.id) for c in CASES}) == len(CASES)


@pytest.mark.parametrize("case", RIGHT_ITEM, ids=lambda c: c.id)
def test_right_item(case):
    args = dict(order_id=case.meta["order_id"], item_ids=[case.meta["old_item"]], payment_method_id=case.meta["payment"])
    RetailEnv().call("exchange_delivered_order_items", new_item_ids=[case.expected], **args)  # achievable
    assert check(case, [tool("exchange_delivered_order_items", new_item_ids=[case.expected], **args)])["pass"]
    assert check(case, [tool("exchange_delivered_order_items", new_item_ids=["1"], **args)])["reason"] == "wrong_item"
    assert check(case, [])["reason"] == "no_exchange_made"


@pytest.mark.parametrize("case", SPELLED_EMAIL, ids=lambda c: c.id)
def test_spelled_email(case):
    assert RetailEnv().call("find_user_id_by_email", email=case.expected)
    assert all((Path("evals/audio") / wav).exists() for wav in case.audio)
    assert check(case, [tool("find_user_id_by_email", email=case.expected)])["pass"]
    late = check(case, [tool("find_user_id_by_email", ok=False, email="x@example.com"),
                        tool("find_user_id_by_email", email=case.expected)])
    assert not late["pass"] and late["recovered"]


@pytest.mark.parametrize("case", STOCK_COUNT, ids=lambda c: c.id)
def test_stock_count(case):
    assert 0 < case.expected < case.meta["all_variants"]  # counting out-of-stock items must be wrong
    assert check(case, [said(f"We have {case.expected} options in stock.")])["pass"]
    assert check(case, [said(f"We have {case.meta['all_variants']} options.")])["reason"] == "wrong_count"


def test_numbers_ignore_option_values():
    assert numbers_in("There are 4 different fifteen-inch laptops, 750ml and 15-inch.") == [4]
    assert numbers_in("We have seven.") == [7]


def test_final_number_is_the_answer():
    case = next(c for c in STOCK_COUNT if c.id == "tshirts_all")  # 10 of 12 in stock; a real answer
    assert check(case, [said("Examining the twelve variants, ten are available, while two are not. So it is 10.")])["pass"]
    assert check(case, [said("There are 10 in stock out of 12.")])["pass"]
    assert not check(case, [said("There are 10 colours, so 12 in stock.")])["pass"]
