"""The item ordered must match what the customer agreed to. Uses the real failed call (task 106)."""

import asyncio

import pytest
from livekit.agents import ToolError

from retail.agent_tools import CheckedRetailAgent, check_requested_options
from retail.env import RetailEnv, load_db

XL, XXL = "2060066974", "3799046073"


def exchange(new_item, options):
    env, log = RetailEnv(), []
    agent = CheckedRetailAgent(instructions="x", env=env, on_call=log.append)
    coro = agent.exchange_delivered_order_items("#W3388163", ["9354168549"], [new_item], [options], "paypal_5334408")
    return env, log, coro


def test_said_xl_sent_xxl_is_refused():
    env, log, coro = exchange(XXL, "color: black, size: XL, material: cotton")
    with pytest.raises(ToolError) as e:
        asyncio.run(coro)
    assert "size: XXL" in str(e.value) and XL in str(e.value)
    assert env.db == load_db()  # nothing written
    assert log[0]["safety_check"] and not log[0]["ok"]


def test_matching_item_goes_through():
    env, log, coro = exchange(XL, "Colour: Black, size: xl")
    asyncio.run(coro)
    assert env.db["orders"]["#W3388163"]["status"] == "exchange requested"
    assert "requested_options" not in log[0]["arguments"]  # the log still replays in the τ² grader


@pytest.mark.parametrize("options", [[], [""], ["black XL"], ["flavour: mint"], ["size: XL", "size: XL"]])
def test_unusable_options_are_refused(options):
    assert check_requested_options(RetailEnv(), [XL], options)


def test_every_item_matches_its_own_options():
    env = RetailEnv()
    for p in env.db["products"].values():
        for i, v in p["variants"].items():
            text = ", ".join(f"{k}: {x}" for k, x in v["options"].items())
            assert check_requested_options(env, [i], [text]) is None, (i, text)
