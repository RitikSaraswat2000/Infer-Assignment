"""τ²-bench retail domain, ported to plain Python dicts.

The logic of every tool mirrors `tau2/domains/retail/tools.py` (sierra-research/tau2-bench,
MIT) line for line, including its quirks, so that replaying a task's gold actions here gives
the same final database as τ² does. This module has no LiveKit dependency: the voice agent
and the grader both drive the same `RetailEnv`.
"""

from __future__ import annotations

import copy
import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "retail"

# Tools that change the database. Everything else is read-only (or generic).
WRITE_TOOLS = frozenset(
    {
        "cancel_pending_order",
        "exchange_delivered_order_items",
        "modify_pending_order_address",
        "modify_pending_order_items",
        "modify_pending_order_payment",
        "modify_user_address",
        "return_delivered_order_items",
    }
)


class ToolFailure(Exception):
    """A tool refused the call. The message is shown to the model, as in τ² ("Error: ...")."""


@lru_cache(maxsize=1)
def _pristine_db_json() -> str:
    return (DATA_DIR / "db.json").read_text()


def load_db() -> dict[str, Any]:
    """A fresh, independent copy of the initial retail database."""
    return json.loads(_pristine_db_json())


@lru_cache(maxsize=1)
def load_tasks() -> dict[str, dict[str, Any]]:
    tasks = json.loads((DATA_DIR / "tasks.json").read_text())
    return {t["id"]: t for t in tasks}


def load_policy() -> str:
    return (DATA_DIR / "policy.md").read_text()


def fold_for_match(text: str) -> str:
    """Same normalisation τ² uses for spoken names and emails: fold accents and case."""
    decomposed = unicodedata.normalize("NFD", text.strip())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _is_gift_card(payment_method: dict[str, Any]) -> bool:
    return payment_method.get("source") == "gift_card"


class RetailEnv:
    """One customer conversation's worth of retail state, plus a log of every tool call."""

    def __init__(self, db: dict[str, Any] | None = None) -> None:
        self.db = db if db is not None else load_db()
        self.calls: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ dispatch

    def call(self, name: str, **kwargs: Any) -> Any:
        """Run tool `name`, log it, and return its result. Raises ToolFailure on refusal."""
        fn = getattr(self, name, None)
        if fn is None or name.startswith("_") or name not in TOOL_NAMES:
            raise ToolFailure(f"Unknown tool {name}")
        entry: dict[str, Any] = {"name": name, "arguments": kwargs}
        try:
            result = fn(**kwargs)
        except ToolFailure as e:
            entry["error"] = str(e)
            self.calls.append(entry)
            raise
        entry["ok"] = True
        self.calls.append(entry)
        return result

    # ------------------------------------------------------------------ lookups

    def _get_order(self, order_id: str) -> dict[str, Any]:
        if order_id not in self.db["orders"]:
            raise ToolFailure("Order not found")
        return self.db["orders"][order_id]

    def _get_user(self, user_id: str) -> dict[str, Any]:
        if user_id not in self.db["users"]:
            raise ToolFailure("User not found")
        return self.db["users"][user_id]

    def _get_product(self, product_id: str) -> dict[str, Any]:
        if product_id not in self.db["products"]:
            raise ToolFailure("Product not found")
        return self.db["products"][product_id]

    def _get_item(self, item_id: str) -> dict[str, Any]:
        for product in self.db["products"].values():
            if item_id in product["variants"]:
                return product["variants"][item_id]
        raise ToolFailure("Item not found")

    def _get_variant(self, product_id: str, variant_id: str) -> dict[str, Any]:
        product = self._get_product(product_id)
        if variant_id not in product["variants"]:
            raise ToolFailure("Variant not found")
        return product["variants"][variant_id]

    def _get_payment_method(self, user_id: str, payment_method_id: str) -> dict[str, Any]:
        user = self._get_user(user_id)
        if payment_method_id not in user["payment_methods"]:
            raise ToolFailure("Payment method not found")
        return user["payment_methods"][payment_method_id]

    # ------------------------------------------------------------------ tools

    def calculate(self, expression: str) -> str:
        if not all(char in "0123456789+-*/(). " for char in expression):
            raise ToolFailure("Invalid characters in expression")
        try:
            return str(round(float(eval(expression, {"__builtins__": None}, {})), 2))
        except Exception as e:  # malformed expression, division by zero
            raise ToolFailure(f"Invalid expression: {e}") from e

    def cancel_pending_order(self, order_id: str, reason: str) -> dict[str, Any]:
        order = self._get_order(order_id)
        if order["status"] != "pending":
            raise ToolFailure("Non-pending order cannot be cancelled")
        if reason not in {"no longer needed", "ordered by mistake"}:
            raise ToolFailure("Invalid reason")

        refunds = []
        for payment in order["payment_history"]:
            payment_id = payment["payment_method_id"]
            refunds.append(
                {"transaction_type": "refund", "amount": payment["amount"], "payment_method_id": payment_id}
            )
            payment_method = self._get_payment_method(order["user_id"], payment_id)
            if _is_gift_card(payment_method):
                payment_method["balance"] = round(payment_method["balance"] + payment["amount"], 2)

        order["status"] = "cancelled"
        order["cancel_reason"] = reason
        order["payment_history"].extend(refunds)
        return order

    def exchange_delivered_order_items(
        self, order_id: str, item_ids: list[str], new_item_ids: list[str], payment_method_id: str
    ) -> dict[str, Any]:
        order = self._get_order(order_id)
        if order["status"] != "delivered":
            raise ToolFailure("Non-delivered order cannot be exchanged")

        all_item_ids = [item["item_id"] for item in order["items"]]
        for item_id in item_ids:
            if item_ids.count(item_id) > all_item_ids.count(item_id):
                raise ToolFailure(f"Number of {item_id} not found.")

        if len(item_ids) != len(new_item_ids):
            raise ToolFailure("The number of items to be exchanged should match.")

        diff_price = 0.0
        for item_id, new_item_id in zip(item_ids, new_item_ids):
            item = next((i for i in order["items"] if i["item_id"] == item_id), None)
            if item is None:
                raise ToolFailure(f"Item {item_id} not found")
            variant = self._get_variant(item["product_id"], new_item_id)
            if not variant["available"]:
                raise ToolFailure(f"New item {new_item_id} not found or available")
            diff_price += variant["price"] - item["price"]
        diff_price = round(diff_price, 2)

        payment_method = self._get_payment_method(order["user_id"], payment_method_id)
        if _is_gift_card(payment_method) and payment_method["balance"] < diff_price:
            raise ToolFailure("Insufficient gift card balance to pay for the price difference")

        order["status"] = "exchange requested"
        order["exchange_items"] = sorted(item_ids)
        order["exchange_new_items"] = sorted(new_item_ids)
        order["exchange_payment_method_id"] = payment_method_id
        order["exchange_price_difference"] = diff_price
        return order

    def find_user_id_by_name_zip(self, first_name: str, last_name: str, zip: str) -> str:
        wanted_first, wanted_last = fold_for_match(first_name), fold_for_match(last_name)
        matches = [
            user_id
            for user_id, user in self.db["users"].items()
            if fold_for_match(user["name"]["first_name"]) == wanted_first
            and fold_for_match(user["name"]["last_name"]) == wanted_last
            and user["address"]["zip"] == zip
        ]
        if len(matches) == 1:
            return matches[0]
        if matches:
            raise ToolFailure("User lookup is ambiguous")
        raise ToolFailure("User not found")

    def find_user_id_by_email(self, email: str) -> str:
        wanted = fold_for_match(email)
        matches = [uid for uid, u in self.db["users"].items() if fold_for_match(u["email"]) == wanted]
        if len(matches) == 1:
            return matches[0]
        if matches:
            raise ToolFailure("User lookup is ambiguous")
        raise ToolFailure("User not found")

    def get_order_details(self, order_id: str) -> dict[str, Any]:
        return self._get_order(order_id)

    def get_product_details(self, product_id: str) -> dict[str, Any]:
        return self._get_product(product_id)

    def get_item_details(self, item_id: str) -> dict[str, Any]:
        return self._get_item(item_id)

    def get_user_details(self, user_id: str) -> dict[str, Any]:
        return self._get_user(user_id)

    def list_all_product_types(self) -> str:
        return json.dumps({p["name"]: p["product_id"] for p in self.db["products"].values()}, sort_keys=True)

    def modify_pending_order_address(
        self, order_id: str, address1: str, address2: str, city: str, state: str, country: str, zip: str
    ) -> dict[str, Any]:
        order = self._get_order(order_id)
        if "pending" not in order["status"]:
            raise ToolFailure("Non-pending order cannot be modified")
        order["address"] = {
            "address1": address1, "address2": address2, "city": city,
            "state": state, "country": country, "zip": zip,
        }
        return order

    def modify_pending_order_items(
        self, order_id: str, item_ids: list[str], new_item_ids: list[str], payment_method_id: str
    ) -> dict[str, Any]:
        order = self._get_order(order_id)
        if order["status"] != "pending":
            raise ToolFailure("Non-pending order cannot be modified")

        all_item_ids = [item["item_id"] for item in order["items"]]
        for item_id in item_ids:
            if item_ids.count(item_id) > all_item_ids.count(item_id):
                raise ToolFailure(f"{item_id} not found")

        if len(item_ids) != len(new_item_ids):
            raise ToolFailure("The number of items to be exchanged should match")

        diff_price = 0.0
        variant: dict[str, Any] | None = None
        for item_id, new_item_id in zip(item_ids, new_item_ids):
            if item_id == new_item_id:
                raise ToolFailure("The new item id should be different from the old item id")
            item = next((i for i in order["items"] if i["item_id"] == item_id), None)
            if item is None:
                raise ToolFailure(f"Item {item_id} not found")
            variant = self._get_variant(item["product_id"], new_item_id)
            if not variant["available"]:
                raise ToolFailure(f"New item {new_item_id} not found or available")
            diff_price += variant["price"] - item["price"]

        payment_method = self._get_payment_method(order["user_id"], payment_method_id)
        if _is_gift_card(payment_method) and payment_method["balance"] < diff_price:
            raise ToolFailure("Insufficient gift card balance to pay for the new item")

        order["payment_history"].append(
            {
                "transaction_type": "payment" if diff_price > 0 else "refund",
                "amount": abs(diff_price),
                "payment_method_id": payment_method_id,
            }
        )
        if _is_gift_card(payment_method):
            payment_method["balance"] = round(payment_method["balance"] - diff_price, 2)

        # τ² quirk kept on purpose: every modified item gets the price/options of the *last*
        # variant looked up above. Gold DB states are generated with this behaviour.
        for item_id, new_item_id in zip(item_ids, new_item_ids):
            item = next((i for i in order["items"] if i["item_id"] == item_id), None)
            if item is None:
                raise ToolFailure(f"Item {item_id} not found")
            item["item_id"] = new_item_id
            item["price"] = variant["price"]
            item["options"] = copy.deepcopy(variant["options"])
        order["status"] = "pending (item modified)"
        return order

    def modify_pending_order_payment(self, order_id: str, payment_method_id: str) -> dict[str, Any]:
        order = self._get_order(order_id)
        if "pending" not in order["status"]:
            raise ToolFailure("Non-pending order cannot be modified")

        payment_method = self._get_payment_method(order["user_id"], payment_method_id)
        history = order["payment_history"]
        if len(history) != 1 or history[0]["transaction_type"] != "payment":
            raise ToolFailure("There should be exactly one payment for a pending order")
        if history[0]["payment_method_id"] == payment_method_id:
            raise ToolFailure("The new payment method should be different from the current one")

        amount = history[0]["amount"]
        if _is_gift_card(payment_method) and payment_method["balance"] < amount:
            raise ToolFailure("Insufficient gift card balance to pay for the order")

        old_id = history[0]["payment_method_id"]
        history.extend(
            [
                {"transaction_type": "payment", "amount": amount, "payment_method_id": payment_method_id},
                {"transaction_type": "refund", "amount": amount, "payment_method_id": old_id},
            ]
        )
        if _is_gift_card(payment_method):
            payment_method["balance"] = round(payment_method["balance"] - amount, 2)
        old_payment_method = self._get_payment_method(order["user_id"], old_id)
        if _is_gift_card(old_payment_method):
            old_payment_method["balance"] = round(old_payment_method["balance"] + amount, 2)
        return order

    def modify_user_address(
        self, user_id: str, address1: str, address2: str, city: str, state: str, country: str, zip: str
    ) -> dict[str, Any]:
        user = self._get_user(user_id)
        user["address"] = {
            "address1": address1, "address2": address2, "city": city,
            "state": state, "country": country, "zip": zip,
        }
        return user

    def return_delivered_order_items(
        self, order_id: str, item_ids: list[str], payment_method_id: str
    ) -> dict[str, Any]:
        order = self._get_order(order_id)
        if order["status"] != "delivered":
            raise ToolFailure("Non-delivered order cannot be returned")

        payment_method = self._get_payment_method(order["user_id"], payment_method_id)
        if (
            not _is_gift_card(payment_method)
            and payment_method_id != order["payment_history"][0]["payment_method_id"]
        ):
            raise ToolFailure("Payment method should be the original payment method")

        all_item_ids = [item["item_id"] for item in order["items"]]
        for item_id in item_ids:
            if item_ids.count(item_id) > all_item_ids.count(item_id):
                raise ToolFailure("Some item not found")

        order["status"] = "return requested"
        order["return_items"] = sorted(item_ids)
        order["return_payment_method_id"] = payment_method_id
        return order

    def transfer_to_human_agents(self, summary: str) -> str:
        return "Transfer successful"


TOOL_NAMES = frozenset(
    {
        "calculate",
        "cancel_pending_order",
        "exchange_delivered_order_items",
        "find_user_id_by_name_zip",
        "find_user_id_by_email",
        "get_order_details",
        "get_product_details",
        "get_item_details",
        "get_user_details",
        "list_all_product_types",
        "modify_pending_order_address",
        "modify_pending_order_items",
        "modify_pending_order_payment",
        "modify_user_address",
        "return_delivered_order_items",
        "transfer_to_human_agents",
    }
)
