"""LiveKit function tools for the retail domain.

Descriptions are τ²'s tool docstrings, so the model sees the same tool contract as in the
benchmark. Every tool goes through `RetailEnv.call`, which logs it; the recorder hooks in
through `on_call` to put the call on the conversation timeline.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from livekit.agents import Agent, ToolError, function_tool

from .env import RetailEnv, ToolFailure


class RetailToolsAgent(Agent):
    def __init__(
        self,
        *,
        instructions: str,
        env: RetailEnv,
        on_call: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        super().__init__(instructions=instructions)
        self._env = env
        self._on_call = on_call

    def _run(self, name: str, **kwargs: Any) -> str:
        started = time.time()
        try:
            result = self._env.call(name, **kwargs)
        except ToolFailure as e:
            if self._on_call:
                self._on_call({"kind": "tool", "name": name, "arguments": kwargs, "ok": False,
                               "error": str(e), "created_at": started})
            raise ToolError(f"Error: {e}") from e
        if self._on_call:
            self._on_call({"kind": "tool", "name": name, "arguments": kwargs, "ok": True, "created_at": started})
        return result if isinstance(result, str) else json.dumps(result)

    @function_tool
    async def calculate(self, expression: str) -> str:
        """Calculate the result of a mathematical expression.

        Args:
            expression: The mathematical expression to calculate, such as '2 + 2'. The expression can contain numbers, operators (+, -, *, /), parentheses, and spaces.
        """
        return self._run("calculate", expression=expression)

    @function_tool
    async def cancel_pending_order(self, order_id: str, reason: str) -> str:
        """Cancel a pending order. If the order is already processed or delivered, it cannot be cancelled. The agent needs to explain the cancellation detail and ask for explicit user confirmation (yes/no) to proceed. If the user confirms, the order status will be changed to 'cancelled' and the payment will be refunded. The refund will be added to the user's gift card balance immediately if the payment was made using a gift card, otherwise the refund would take 5-7 business days to process. The function returns the order details after the cancellation.

        Args:
            order_id: The order id, such as '#W0000000'. Be careful there is a '#' symbol at the beginning of the order id.
            reason: The reason for cancellation, which should be either 'no longer needed' or 'ordered by mistake'.
        """
        return self._run("cancel_pending_order", order_id=order_id, reason=reason)

    @function_tool
    async def exchange_delivered_order_items(
        self, order_id: str, item_ids: list[str], new_item_ids: list[str], payment_method_id: str
    ) -> str:
        """Exchange items in a delivered order to new items of the same product type. For a delivered order, return or exchange can be only done once by the agent. The agent needs to explain the exchange detail and ask for explicit user confirmation (yes/no) to proceed.

        Args:
            order_id: The order id, such as '#W0000000'. Be careful there is a '#' symbol at the beginning of the order id.
            item_ids: The item ids to be exchanged, each such as '1008292230'. There could be duplicate items in the list.
            new_item_ids: The item ids to be exchanged for, each such as '1008292230'. There could be duplicate items in the list. Each new item id should match the item id in the same position and be of the same product.
            payment_method_id: The payment method id to pay or receive refund for the item price difference, such as 'gift_card_0000000' or 'credit_card_0000000'. These can be looked up from the user or order details.
        """
        return self._run(
            "exchange_delivered_order_items",
            order_id=order_id, item_ids=list(item_ids), new_item_ids=list(new_item_ids),
            payment_method_id=payment_method_id,
        )

    @function_tool
    async def find_user_id_by_name_zip(self, first_name: str, last_name: str, zip: str) -> str:
        """Find user id by first name, last name, and zip code. If the user is not found, the function will return an error message. By default, find user id by email, and only call this function if the user is not found by email or cannot remember email.

        Args:
            first_name: The first name of the customer, such as 'John'.
            last_name: The last name of the customer, such as 'Doe'.
            zip: The zip code of the customer, such as '12345'.
        """
        return self._run("find_user_id_by_name_zip", first_name=first_name, last_name=last_name, zip=zip)

    @function_tool
    async def find_user_id_by_email(self, email: str) -> str:
        """Find user id by email. If the user is not found, the function will return an error message.

        Args:
            email: The email of the user, such as 'something@example.com'.
        """
        return self._run("find_user_id_by_email", email=email)

    @function_tool
    async def get_order_details(self, order_id: str) -> str:
        """Get the status and details of an order.

        Args:
            order_id: The order id, such as '#W0000000'. Be careful there is a '#' symbol at the beginning of the order id.
        """
        return self._run("get_order_details", order_id=order_id)

    @function_tool
    async def get_product_details(self, product_id: str) -> str:
        """Get the inventory details of a product.

        Args:
            product_id: The product id, such as '6086499569'. Be careful the product id is different from the item id.
        """
        return self._run("get_product_details", product_id=product_id)

    @function_tool
    async def get_item_details(self, item_id: str) -> str:
        """Get the inventory details of an item.

        Args:
            item_id: The item id, such as '6086499569'. Be careful the item id is different from the product id.
        """
        return self._run("get_item_details", item_id=item_id)

    @function_tool
    async def get_user_details(self, user_id: str) -> str:
        """Get the details of a user, including their orders.

        Args:
            user_id: The user id, such as 'sara_doe_496'.
        """
        return self._run("get_user_details", user_id=user_id)

    @function_tool
    async def list_all_product_types(self) -> str:
        """List the name and product id of all product types. Each product type has a variety of different items with unique item ids and options. There are only 50 product types in the store."""
        return self._run("list_all_product_types")

    @function_tool
    async def modify_pending_order_address(
        self, order_id: str, address1: str, address2: str, city: str, state: str, country: str, zip: str
    ) -> str:
        """Modify the shipping address of a pending order. The agent needs to explain the modification detail and ask for explicit user confirmation (yes/no) to proceed.

        Args:
            order_id: The order id, such as '#W0000000'. Be careful there is a '#' symbol at the beginning of the order id.
            address1: The first line of the address, such as '123 Main St'.
            address2: The second line of the address, such as 'Apt 1' or ''.
            city: The city, such as 'San Francisco'.
            state: The state, such as 'CA'.
            country: The country, such as 'USA'.
            zip: The zip code, such as '12345'.
        """
        return self._run(
            "modify_pending_order_address", order_id=order_id, address1=address1, address2=address2,
            city=city, state=state, country=country, zip=zip,
        )

    @function_tool
    async def modify_pending_order_items(
        self, order_id: str, item_ids: list[str], new_item_ids: list[str], payment_method_id: str
    ) -> str:
        """Modify items in a pending order to new items of the same product type. For a pending order, this function can only be called once. The agent needs to explain the exchange detail and ask for explicit user confirmation (yes/no) to proceed.

        Args:
            order_id: The order id, such as '#W0000000'. Be careful there is a '#' symbol at the beginning of the order id.
            item_ids: The item ids to be modified, each such as '1008292230'. There could be duplicate items in the list.
            new_item_ids: The item ids to be modified for, each such as '1008292230'. There could be duplicate items in the list. Each new item id should match the item id in the same position and be of the same product.
            payment_method_id: The payment method id to pay or receive refund for the item price difference, such as 'gift_card_0000000' or 'credit_card_0000000'. These can be looked up from the user or order details.
        """
        return self._run(
            "modify_pending_order_items",
            order_id=order_id, item_ids=list(item_ids), new_item_ids=list(new_item_ids),
            payment_method_id=payment_method_id,
        )

    @function_tool
    async def modify_pending_order_payment(self, order_id: str, payment_method_id: str) -> str:
        """Modify the payment method of a pending order. The agent needs to explain the modification detail and ask for explicit user confirmation (yes/no) to proceed.

        Args:
            order_id: The order id, such as '#W0000000'. Be careful there is a '#' symbol at the beginning of the order id.
            payment_method_id: The payment method id to pay or receive refund for the item price difference, such as 'gift_card_0000000' or 'credit_card_0000000'. These can be looked up from the user or order details.
        """
        return self._run("modify_pending_order_payment", order_id=order_id, payment_method_id=payment_method_id)

    @function_tool
    async def modify_user_address(
        self, user_id: str, address1: str, address2: str, city: str, state: str, country: str, zip: str
    ) -> str:
        """Modify the default address of a user. The agent needs to explain the modification detail and ask for explicit user confirmation (yes/no) to proceed.

        Args:
            user_id: The user id, such as 'sara_doe_496'.
            address1: The first line of the address, such as '123 Main St'.
            address2: The second line of the address, such as 'Apt 1' or ''.
            city: The city, such as 'San Francisco'.
            state: The state, such as 'CA'.
            country: The country, such as 'USA'.
            zip: The zip code, such as '12345'.
        """
        return self._run(
            "modify_user_address", user_id=user_id, address1=address1, address2=address2,
            city=city, state=state, country=country, zip=zip,
        )

    @function_tool
    async def return_delivered_order_items(self, order_id: str, item_ids: list[str], payment_method_id: str) -> str:
        """Return some items of a delivered order. The order status will be changed to 'return requested'. The agent needs to explain the return detail and ask for explicit user confirmation (yes/no) to proceed. The user will receive follow-up email for how and where to return the item.

        Args:
            order_id: The order id, such as '#W0000000'. Be careful there is a '#' symbol at the beginning of the order id.
            item_ids: The item ids to be returned, each such as '1008292230'. There could be duplicate items in the list.
            payment_method_id: The payment method id to pay or receive refund for the item price difference, such as 'gift_card_0000000' or 'credit_card_0000000'. These can be looked up from the user or order details.
        """
        return self._run(
            "return_delivered_order_items", order_id=order_id, item_ids=list(item_ids),
            payment_method_id=payment_method_id,
        )

    @function_tool
    async def transfer_to_human_agents(self, summary: str) -> str:
        """Transfer the user to a human agent, with a summary of the user's issue. Only transfer if
         - the user explicitly asks for a human agent
         - given the policy and the available tools, you cannot solve the user's issue.

        Args:
            summary: A summary of the user's issue.
        """
        return self._run("transfer_to_human_agents", summary=summary)
