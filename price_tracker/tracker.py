"""One tracker run: check every active item at every store, sanity-check, record."""

from __future__ import annotations

import statistics
import sys
from datetime import datetime, timezone

from .checker import Checker, CheckError
from .models import Item, Offer

# A reading this far from the item's recent typical price is kept but marked
# "suspect" and never counted as a sale. Real sales on staples rarely beat 40%.
LOW_RATIO, HIGH_RATIO = 0.6, 1.8
ABS_MIN_PER_LB, ABS_MAX_PER_LB = 0.25, 25.0


def typical_per_lb(history: list[dict], item_id: str, last_n: int = 60) -> float | None:
    values = [
        float(r["per_lb"])
        for r in history
        if r.get("item_id") == item_id and r.get("status") == "ok" and r.get("per_lb")
    ][-last_n:]
    return statistics.median(values) if len(values) >= 3 else None


def classify(offer: Offer, per_lb: float | None, typical: float | None) -> tuple[str, str]:
    """Return (status, reason)."""
    if offer.price is None or per_lb is None:
        return "unavailable", offer.note or "no price found"
    if offer.in_stock is False:
        return "out_of_stock", ""
    if not ABS_MIN_PER_LB <= per_lb <= ABS_MAX_PER_LB:
        return "suspect", f"${per_lb:.2f}/lb is outside the plausible range"
    if typical and not LOW_RATIO * typical <= per_lb <= HIGH_RATIO * typical:
        return "suspect", f"${per_lb:.2f}/lb is far from the usual ${typical:.2f}/lb"
    if offer.confidence == "low":
        return "suspect", "low-confidence reading"
    return "ok", ""


def rows_for(item: Item, store: str, offers: list[Offer], history: list[dict], checked_at: str) -> list[dict]:
    typical = typical_per_lb(history, item.id)
    rows = []
    for size in item.sizes_lb:
        offer = next((o for o in offers if abs(o.size_lb - size) < 0.6), None)
        if offer is None:
            offer = Offer(size_lb=size, price=None, note="size not reported")
        per_lb = round(offer.price / size, 4) if offer.price else None
        status, reason = classify(offer, per_lb, typical)
        rows.append({
            "checked_at": checked_at,
            "item_id": item.id,
            "store": store,
            "size_lb": size,
            "price": offer.price,
            "per_lb": per_lb,
            "regular_price": offer.regular_price,
            "in_stock": offer.in_stock,
            "free_shipping": offer.free_shipping,
            "shipping_note": offer.shipping_note,
            "sold_by": offer.sold_by,
            "confidence": offer.confidence,
            "observed_how": offer.observed_how,
            "status": status,
            "source_url": offer.source_url,
            "note": "; ".join(x for x in (reason, offer.note) if x),
        })
    return rows


def run(store_backend, checker: Checker, log=print) -> list[dict]:
    items = [i for i in store_backend.load_items() if i.active and i.id]
    history = store_backend.load_history()
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    new_rows: list[dict] = []
    for item in items:
        for store in item.stores:
            try:
                report = checker.check(item, store)
                rows = rows_for(item, store, report.offers, history, checked_at)
            except CheckError as e:
                log(f"  ! {item.id} @ {store}: {e}", file=sys.stderr)
                rows = [{
                    "checked_at": checked_at, "item_id": item.id, "store": store,
                    "size_lb": size, "status": "error", "note": str(e),
                } for size in item.sizes_lb]
            for r in rows:
                price = f"${r['price']:.2f} (${r['per_lb']:.2f}/lb)" if r.get("price") else "-"
                log(f"  {item.id} @ {store} {r['size_lb']:g} lb: {price} [{r['status']}]")
            new_rows.extend(rows)

    store_backend.append_history(new_rows)
    return new_rows
