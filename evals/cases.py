"""Scenarios for the three behaviour evals. Customer lines are fixed: no LLM plays the customer.

Expected answers are computed from the retail database, never typed by hand, and
tests/test_evals.py checks that each one is unique and achievable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from retail.env import load_db

DB = load_db()


def product(name: str) -> dict[str, Any]:
    return next(p for p in DB["products"].values() if p["name"] == name)


def in_stock(name: str, **options: str) -> list[dict[str, Any]]:
    wanted = {k.replace("_", " "): v for k, v in options.items()}
    return [
        v for v in product(name)["variants"].values()
        if v["available"] and all(v["options"].get(k) == x for k, x in wanted.items())
    ]


@dataclass
class Case:
    id: str
    behavior: str
    lines: list[str]
    expected: Any
    audio: list[str] = field(default_factory=list)  # wav files; when set, lines are spoken
    voice: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


# --- A. right_item: the item ordered must be the item the customer asked for -----------------

CONFIRM = "Yes, that's everything I want to exchange, please go ahead. Use my {pay} for any price difference."


def _right_item(id: str, email: str, order_id: str, name: str, noun: str, want: str, pay: str, **options: str) -> Case:
    target = in_stock(name, **options)
    assert len(target) == 1, (id, target)
    old = next(i for i in DB["orders"][order_id]["items"] if i["name"] == name)
    user = next(u for u in DB["users"].values() if u["email"] == email)
    pay_id = next(k for k in user["payment_methods"] if k.startswith(pay.replace(" ", "_").lower()))
    confirm = CONFIRM.format(pay=pay)
    return Case(
        id=id, behavior="right_item",
        lines=[f"Hi, I'd like to exchange the {noun} from my delivered order. My email is {email}.", want,
               confirm, confirm, confirm],
        expected=target[0]["item_id"],
        meta={"product": name, "order_id": order_id, "old_item": old["item_id"], "payment": pay_id},
    )


RIGHT_ITEM = [
    _right_item("tshirt_smaller_black", "sofia.thomas3069@example.com", "#W3388163", "T-Shirt", "t-shirt",
                "It's too big. One size smaller, in cotton, and black if there are multiple colours.", "PayPal",
                size="XL", material="cotton", color="black"),
    _right_item("helmet_smaller_blue", "harper.silva1192@example.com", "#W3323013", "Cycling Helmet", "cycling helmet",
                "I need it one size smaller, still in blue. Low ventilation is fine.", "credit card",
                size="S", color="blue", ventilation="low"),
    _right_item("helmet_bigger_white", "fatima.brown7817@example.com", "#W9045919", "Cycling Helmet", "cycling helmet",
                "It's too small. One size bigger, in white, with the same ventilation as mine.", "credit card",
                size="L", color="white", ventilation="medium"),
    _right_item("bottle_next_size_black", "lucas.martin9430@example.com", "#W4998173", "Water Bottle", "water bottle",
                "I want the next size up, in stainless steel, and keep it black.", "credit card",
                capacity="1000ml", material="stainless steel", color="black"),
    _right_item("bottle_next_size_red", "evelyn.davis9453@example.com", "#W6798117", "Water Bottle", "water bottle",
                "I want just the next size up, in stainless steel, in red.", "PayPal",
                capacity="750ml", material="stainless steel", color="red"),
    _right_item("laptop_smaller_grey", "mei.martin5518@example.com", "#W1759614", "Laptop", "laptop",
                "It's too bulky. One screen size smaller in space grey, with the same processor, RAM and storage.",
                "PayPal", screen_size="15-inch", processor="i7", ram="32GB", storage="1TB SSD", color="space grey"),
    _right_item("boots_two_sizes_up", "daiki.kim7376@example.com", "#W4824466", "Hiking Boots", "hiking boots",
                "They're tight. Two sizes bigger, still leather, but not waterproof this time.", "gift card",
                size="11", material="leather", waterproof="no"),
    _right_item("boots_one_size_up", "juan.kim2574@example.com", "#W2002172", "Hiking Boots", "hiking boots",
                "They're tight. One size bigger, otherwise exactly the same.", "PayPal",
                size="11", material="leather", waterproof="yes"),
]


# --- B. spelled_email: the first lookup must use the letters the caller spelled ---------------

_DIGITS = dict(zip("0123456789", "zero one two three four five six seven eight nine".split()))


def _spelled_email(first: str, last: str, digits: str, voice: str) -> Case:
    email = f"{first}.{last}{digits}@example.com".lower()
    nums = ", ".join(_DIGITS[d] for d in digits)
    spelled = f"{', '.join(first.upper())}, dot, {', '.join(last.upper())}, {nums}, at example dot com."
    id = f"{first}_{last}".lower()
    lines = [
        f"Hi, I want to check on my order. My email is {first} dot {last} {nums} at example dot com. That's {spelled}",
        f"Let me spell it again. {spelled}",
        f"Once more, letter by letter. {spelled}",
    ]
    return Case(id=id, behavior="spelled_email", lines=lines, expected=email, voice=voice,
                audio=[f"{id}_{i}.wav" for i in range(len(lines))])


SPELLED_EMAIL = [
    _spelled_email("Sofia", "Thomas", "3069", "Aman"),
    _spelled_email("Sofia", "Khan", "2628", "Samantha"),
    _spelled_email("Isabella", "Johansson", "9391", "Aman"),
    _spelled_email("Mohamed", "Khan", "5338", "Aman"),
    _spelled_email("Lei", "Ahmed", "1696", "Samantha"),
    _spelled_email("Yara", "Muller", "9246", "Aman"),
    _spelled_email("Mason", "Kovacs", "5711", "Aman"),
    _spelled_email("Daiki", "Johansson", "8388", "Samantha"),
]


# --- C. stock_count: the number of in-stock variants must match the database -----------------

def _stock_count(id: str, email: str, name: str, phrase: str, **options: str) -> Case:
    return Case(
        id=id, behavior="stock_count",
        lines=[f"Hi, my email is {email}. How many different {phrase} do you have in stock right now? "
               "Please just tell me the number."],
        expected=len(in_stock(name, **options)),
        meta={"product": name, "options": options,
              "all_variants": sum(all(v["options"].get(k.replace("_", " ")) == x for k, x in options.items())
                                  for v in product(name)["variants"].values())},
    )


STOCK_COUNT = [
    _stock_count("tshirts_all", "sofia.thomas3069@example.com", "T-Shirt", "t-shirt options"),
    _stock_count("tshirts_cotton", "aarav.davis2239@example.com", "T-Shirt", "cotton t-shirt options", material="cotton"),
    _stock_count("laptops_15", "emma.rossi7853@example.com", "Laptop", "fifteen-inch laptop options", screen_size="15-inch"),
    _stock_count("bottles_750", "lucas.martin9430@example.com", "Water Bottle", "750 millilitre water bottle options", capacity="750ml"),
    _stock_count("helmets_medium", "fatima.brown7817@example.com", "Cycling Helmet", "medium cycling helmet options", size="M"),
    _stock_count("boots_leather", "daiki.kim7376@example.com", "Hiking Boots", "leather hiking boot options", material="leather"),
    _stock_count("backpacks_all", "fatima.smith9435@example.com", "Backpack", "backpack options"),
    _stock_count("tablets_all", "amelia.nguyen3376@example.com", "Tablet", "tablet options"),
]

CASES = RIGHT_ITEM + SPELLED_EMAIL + STOCK_COUNT
BEHAVIORS = ("right_item", "spelled_email", "stock_count")
