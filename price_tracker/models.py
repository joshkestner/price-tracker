"""Data shapes shared by the checker, storage and dashboard."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from pydantic import BaseModel, Field

# Fixed store order. Dashboard colors follow this order, so a store keeps its
# color even when other stores are added or removed from an item.
KNOWN_STORES = ["Amazon", "Chewy", "PetSmart", "Walmart", "Pet Supermarket", "Petsense"]


@dataclass
class Item:
    """One product to track, as written in the Items tab of the sheet."""

    id: str
    name: str
    sizes_lb: list[float]
    stores: list[str]
    target_per_lb: Optional[float] = None
    match_notes: str = ""
    urls: dict[str, str] = field(default_factory=dict)
    active: bool = True

    @classmethod
    def from_row(cls, row: dict) -> "Item":
        def text(key: str) -> str:
            return str(row.get(key, "") or "").strip()

        urls: dict[str, str] = {}
        for part in text("urls").replace("\n", ";").split(";"):
            if "=" in part:
                store, url = part.split("=", 1)
                urls[store.strip()] = url.strip()

        target = text("target_per_lb")
        return cls(
            id=text("id"),
            name=text("name"),
            sizes_lb=[float(s) for s in text("sizes_lb").split(",") if s.strip()],
            stores=[s.strip() for s in text("stores").split(",") if s.strip()],
            target_per_lb=float(target) if target else None,
            match_notes=text("match_notes"),
            urls=urls,
            active=text("active").lower() not in {"no", "false", "0", "n"},
        )


class Offer(BaseModel):
    """What Claude reports for one bag size at one store."""

    size_lb: float
    price: Optional[float] = Field(description="One-time purchase price in USD, before tax")
    regular_price: Optional[float] = None
    in_stock: Optional[bool] = None
    free_shipping: Optional[bool] = None
    shipping_note: str = ""
    sold_by: str = ""
    source_url: str = ""
    observed_how: Literal["product_page", "search_result", "other"] = "other"
    confidence: Literal["high", "medium", "low"] = "low"
    note: str = ""


class StoreReport(BaseModel):
    offers: list[Offer]
    not_found_reason: str = ""


HISTORY_COLUMNS = [
    "checked_at",
    "item_id",
    "store",
    "size_lb",
    "price",
    "per_lb",
    "regular_price",
    "in_stock",
    "free_shipping",
    "shipping_note",
    "sold_by",
    "confidence",
    "observed_how",
    "status",
    "source_url",
    "note",
]

ITEM_COLUMNS = ["id", "name", "match_notes", "sizes_lb", "stores", "target_per_lb", "urls", "active"]
