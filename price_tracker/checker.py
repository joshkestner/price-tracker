"""Looks up current prices with Claude, web search and web fetch.

One API call per (item, store). Claude searches and reads pages on Anthropic's
side, then calls the `report_prices` tool once with what it found. We never
execute anything for that tool; it only exists to get the answer back in a
fixed shape.
"""

from __future__ import annotations

import os
from typing import Protocol

import anthropic
from pydantic import ValidationError

from .models import Item, StoreReport

MODEL = os.environ.get("PRICE_TRACKER_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("PRICE_TRACKER_EFFORT", "medium")
# Server-side refusal fallback; Haiku models have none, so skip it for them.
USE_FALLBACKS = "haiku" not in MODEL
MAX_ROUNDS = 6  # pause_turn continuations + one nudge, then give up

SYSTEM = """You check retail prices for a household price tracker.

Rules:
- Report the ONE-TIME purchase price only. Ignore Subscribe & Save, Autoship,
  Repeat Delivery, membership-only prices, and coupons that need clipping
  (mention a coupon in `note` if you see one, but keep it out of `price`).
- Make sure the product is exactly the one described: same brand, line, flavor,
  variety and package size. Similar products (another flavor, "large breed",
  "sensitive", a different weight) do not count. If you can't find the exact
  product at this store, return no offer for that size and say why.
- Prefer the store's own product page. If it can't be read, a search result
  snippet from the store's own domain is acceptable at lower confidence.
  Prices from deal sites, price trackers or other stores are never acceptable.
- On marketplaces (Amazon, Walmart), prefer offers sold by the store itself and
  put the seller in `sold_by`.
- `regular_price` is the struck-through / "was" price if the page shows one.
- Confidence: high = read from the product page today; medium = store-domain
  search snippet that looks current; low = anything less certain.
- When you are done, call `report_prices` exactly once."""

_NULLABLE_NUM = {"type": ["number", "null"]}
_NULLABLE_BOOL = {"type": ["boolean", "null"]}

REPORT_TOOL = {
    "name": "report_prices",
    "description": "Report the prices found at this store. Call exactly once, after searching.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "offers": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "size": {"type": "number"},
                        "price": _NULLABLE_NUM,
                        "regular_price": _NULLABLE_NUM,
                        "in_stock": _NULLABLE_BOOL,
                        "free_shipping": _NULLABLE_BOOL,
                        "shipping_note": {"type": "string"},
                        "sold_by": {"type": "string"},
                        "source_url": {"type": "string"},
                        "observed_how": {"type": "string", "enum": ["product_page", "search_result", "other"]},
                        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                        "note": {"type": "string"},
                    },
                    "required": [
                        "size", "price", "regular_price", "in_stock", "free_shipping",
                        "shipping_note", "sold_by", "source_url", "observed_how", "confidence", "note",
                    ],
                    "additionalProperties": False,
                },
            },
            "not_found_reason": {"type": "string"},
        },
        "required": ["offers", "not_found_reason"],
        "additionalProperties": False,
    },
}

SERVER_TOOLS = [
    {"type": "web_search_20260209", "name": "web_search", "max_uses": 6,
     "user_location": {"type": "approximate", "country": "US"}},
    {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 4},
]


class CheckError(Exception):
    """The price check for one store failed; the run continues with the others."""


class Checker(Protocol):
    def check(self, item: Item, store: str) -> StoreReport: ...


def build_prompt(item: Item, store: str) -> str:
    sizes = " and ".join(f"{s:g} {item.unit}" for s in item.sizes)
    lines = [
        f"Store: {store}",
        f"Product: {item.name}",
        f"Package sizes to price: {sizes}",
    ]
    if item.match_notes:
        lines.append(f"How to recognize the exact product: {item.match_notes}")
    if store in item.urls:
        lines.append(f"Known product page at this store: {item.urls[store]}")
    lines.append(
        "Find today's one-time price at this store for each package size, "
        "plus stock and shipping information, then call report_prices."
    )
    return "\n".join(lines)


class ClaudeChecker:
    def __init__(self, client: anthropic.Anthropic | None = None):
        self.client = client or anthropic.Anthropic()

    def check(self, item: Item, store: str) -> StoreReport:
        messages: list[dict] = [{"role": "user", "content": build_prompt(item, store)}]
        nudged = False
        for _ in range(MAX_ROUNDS):
            try:
                response = self.client.beta.messages.create(
                    model=MODEL,
                    max_tokens=16000,
                    system=SYSTEM,
                    thinking={"type": "adaptive"},
                    output_config={"effort": EFFORT},
                    tools=[*SERVER_TOOLS, REPORT_TOOL],
                    messages=messages,
                    **({"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
                       if USE_FALLBACKS else {}),
                )
            except anthropic.AuthenticationError as e:
                raise SystemExit("Anthropic API key missing or invalid (ANTHROPIC_API_KEY).") from e
            except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError) as e:
                raise CheckError(f"temporary API problem: {e}") from e
            except anthropic.APIStatusError as e:
                raise CheckError(f"API error {e.status_code}: {e.message}") from e

            if response.stop_reason == "refusal":
                raise CheckError("the model declined this request")

            for block in response.content:
                if block.type == "tool_use" and block.name == "report_prices":
                    try:
                        return StoreReport.model_validate(block.input)
                    except ValidationError as e:
                        raise CheckError(f"malformed report: {e}") from e

            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "pause_turn":
                continue  # server-side search loop paused; resend to resume
            if nudged:
                break
            messages.append({"role": "user", "content": "Call report_prices now with what you found."})
            nudged = True

        raise CheckError("no price report after several attempts")
