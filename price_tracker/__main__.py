"""Command line entry point.

  python -m price_tracker run   [--local FOLDER] [--site DIR]   check prices, record them, rebuild dashboard
  python -m price_tracker dashboard [--local FOLDER] [--site DIR] rebuild dashboard only (no API calls)
  python -m price_tracker demo  [--site DIR]                      preview dashboard with made-up sample data
"""

from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import dashboard
from .storage import CsvStore, open_store
from .tracker import rows_for
from .models import Offer


def main() -> None:
    parser = argparse.ArgumentParser(prog="price_tracker")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "dashboard"):
        p = sub.add_parser(name)
        p.add_argument("--local", metavar="FOLDER", help="use items.csv/history.csv in FOLDER instead of the Google Sheet")
        p.add_argument("--site", default="site", help="where to write the dashboard (default: site/)")
    demo = sub.add_parser("demo")
    demo.add_argument("--site", default="site")
    args = parser.parse_args()

    if args.command == "demo":
        path = build_demo(Path(args.site))
        print(f"Sample dashboard written to {path}")
        return

    backend = open_store(args.local)
    if args.command == "run":
        from .checker import ClaudeChecker
        from .tracker import run

        print("Checking prices...")
        run(backend, ClaudeChecker())

    path = dashboard.build(backend.load_items(), backend.load_history(), args.site)
    print(f"Dashboard written to {path}")


def build_demo(site: Path) -> Path:
    """Made-up history so you can see the dashboard before the first real run."""
    folder = Path(__file__).resolve().parent.parent / "data"
    items = CsvStore(folder).load_items()
    rng = random.Random(7)
    # Rough everyday one-time $/lb for this dog food, from a December 2026 web search.
    base = {"Amazon": 2.08, "Chewy": 2.13, "PetSmart": 2.10, "Walmart": 2.11, "Pet Supermarket": 2.12, "Petsense": 2.15}
    history: list[dict] = []
    today = datetime.now(timezone.utc).replace(hour=13, minute=0, second=0, microsecond=0)
    for days_ago in range(60, -1, -1):
        when = (today - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for item in items:
            for store in item.stores:
                per_lb = base.get(store, 2.1) + rng.uniform(-0.04, 0.04)
                if store == "Pet Supermarket" and 18 <= days_ago <= 24:
                    per_lb = 1.56  # a sale window
                if store == "Amazon" and days_ago <= 2:
                    per_lb = 1.62
                offers = [Offer(size_lb=s, price=round(per_lb * s * (1.03 if s < 40 else 1.0), 2),
                                in_stock=True, free_shipping=True, confidence="high",
                                observed_how="product_page") for s in item.sizes_lb]
                history.extend(rows_for(item, store, offers, history, when))
    return dashboard.build(items, history, site, sample=True)


if __name__ == "__main__":
    main()
