"""Command line entry point.

Daily scheduled task (Claude does the web searches itself; see DAILY_RUN.md):
  python -m price_tracker import-items SHEET.csv   validate the Sheet export, save as data/items.csv
  python -m price_tracker plan                     list today's checks and the rules for each
  python -m price_tracker record RESULTS.json      add the readings to data/history.csv
  python -m price_tracker dashboard                rebuild site/index.html

API mode (GitHub Actions + ANTHROPIC_API_KEY; billed separately from a Claude plan):
  python -m price_tracker run [--local FOLDER]     check prices through the API, record, rebuild dashboard

  python -m price_tracker demo                     preview the dashboard with made-up data
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import ValidationError

from . import dashboard
from .models import ITEM_COLUMNS, Item, Offer, StoreReport
from .storage import CsvStore, open_store
from .tracker import rows_for

DATA = Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    parser = argparse.ArgumentParser(prog="price_tracker")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "dashboard", "plan", "record", "import-items"):
        p = sub.add_parser(name)
        p.add_argument("--local", metavar="FOLDER", default=None if name == "run" else str(DATA),
                       help="folder with items.csv/history.csv" + (" (default: Google Sheet)" if name == "run" else ""))
        p.add_argument("--site", default="site", help="where to write the dashboard (default: site/)")
        if name in ("record", "import-items"):
            p.add_argument("file")
    demo = sub.add_parser("demo")
    demo.add_argument("--site", default="site")
    args = parser.parse_args()

    if args.command == "demo":
        print(f"Sample dashboard written to {build_demo(Path(args.site))}")
        return
    if args.command == "import-items":
        import_items(Path(args.file), Path(args.local))
        return

    backend = open_store(args.local)
    if args.command == "plan":
        print_plan(backend.load_items())
        return
    if args.command == "record":
        record(backend, Path(args.file))
    if args.command == "run":
        from .checker import ClaudeChecker
        from .tracker import run

        print("Checking prices...")
        run(backend, ClaudeChecker())

    path = dashboard.build(backend.load_items(), backend.load_history(), args.site)
    print(f"Dashboard written to {path}")


def import_items(src: Path, folder: Path) -> None:
    """Check the Sheet export and save it as items.csv. Refuses a broken list."""
    with src.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    missing = [c for c in ("id", "name", "sizes", "stores") if c not in (rows[0] if rows else {})]
    if missing:
        sys.exit(f"Sheet is missing columns: {', '.join(missing)}. Expected: {', '.join(ITEM_COLUMNS)}")
    problems, seen = [], set()
    for n, row in enumerate(rows, start=2):
        if not any((v or "").strip() for v in row.values()):
            continue
        item = Item.from_row(row)
        if not item.id or not item.name:
            problems.append(f"row {n}: id and name are required")
        elif item.id in seen:
            problems.append(f"row {n}: duplicate id {item.id!r}")
        elif item.active and (not item.sizes or not item.stores):
            problems.append(f"row {n} ({item.id}): needs at least one size and one store")
        seen.add(item.id)
    if problems:
        sys.exit("Item list has problems, not imported:\n  " + "\n  ".join(problems))
    folder.mkdir(parents=True, exist_ok=True)
    before = set()
    if (folder / "items.csv").exists():
        before = {i.id for i in CsvStore(folder).load_items() if i.id}
    if before - seen:
        print("NOTE: not in the Sheet, so no longer tracked: " + ", ".join(sorted(before - seen)))
    if before and seen - before:
        print("New in the Sheet: " + ", ".join(sorted(seen - before)))
    with (folder / "items.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ITEM_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            if any((v or "").strip() for v in row.values()):
                w.writerow({k: (row.get(k) or "").strip() for k in ITEM_COLUMNS})
    print(f"Imported {len(seen)} item(s) into {folder / 'items.csv'}")


def print_plan(items: list[Item]) -> None:
    from .checker import SYSTEM, build_prompt

    active = [i for i in items if i.active]
    checks = [(i, s) for i in active for s in i.stores]
    print(f"{len(checks)} checks for {len(active)} active item(s).\n")
    print("RULES FOR EVERY CHECK\n" + SYSTEM.replace("call `report_prices` exactly once", "add one entry to the results file") + "\n")
    for n, (item, store) in enumerate(checks, start=1):
        print(f"--- Check {n} (item_id: {item.id}) ---")
        print(build_prompt(item, store).rsplit("\n", 1)[0])
        print()


def record(backend, path: Path) -> None:
    data = json.loads(path.read_text())
    items = {i.id: i for i in backend.load_items()}
    history = backend.load_history()
    checked_at = data.get("checked_at") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    new_rows: list[dict] = []
    for entry in data["results"]:
        item = items.get(entry.get("item_id"))
        if item is None:
            print(f"  ! unknown item_id {entry.get('item_id')!r}, skipped", file=sys.stderr)
            continue
        store = entry["store"]
        try:
            if entry.get("error"):
                raise ValueError(entry["error"])
            report = StoreReport.model_validate({"offers": entry.get("offers", []),
                                                 "not_found_reason": entry.get("not_found_reason", "")})
            rows = rows_for(item, store, report.offers, history, checked_at)
            if not report.offers and report.not_found_reason:
                for r in rows:
                    r["note"] = report.not_found_reason
        except (ValidationError, ValueError) as e:
            rows = [{"checked_at": checked_at, "item_id": item.id, "store": store, "size": s,
                     "unit": item.unit, "status": "error", "note": str(e)[:300]} for s in item.sizes]
        new_rows.extend(rows)
    backend.append_history(new_rows)

    print(f"Recorded {len(new_rows)} reading(s) at {checked_at}.")
    for item in items.values():
        ok = [r for r in new_rows if r["item_id"] == item.id and r["status"] == "ok"]
        if not ok:
            continue
        best = min(ok, key=lambda r: r["per_unit"])
        flag = "  ** BELOW TARGET **" if item.target_per_unit and best["per_unit"] <= item.target_per_unit else ""
        print(f"  {item.name}: best ${best['per_unit']:.2f}/{item.unit} at {best['store']} "
              f"({best['size']:g} {item.unit} for ${best['price']:.2f}){flag}")
    other = [r for r in new_rows if r["status"] != "ok"]
    if other:
        print(f"  {len(other)} reading(s) not OK: " + ", ".join(sorted({"%s (%s)" % (r["store"], r["status"]) for r in other})))


def build_demo(site: Path) -> Path:
    """Made-up history so you can see the dashboard before the first real run."""
    folder = DATA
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
                per_unit = base.get(store, 2.1) + rng.uniform(-0.04, 0.04)
                if store == "Pet Supermarket" and 18 <= days_ago <= 24:
                    per_unit = 1.56  # a sale window
                if store == "Amazon" and days_ago <= 2:
                    per_unit = 1.62
                offers = [Offer(size=s, price=round(per_unit * s * (1.03 if s < 40 else 1.0), 2),
                                in_stock=True, free_shipping=True, confidence="high",
                                observed_how="product_page") for s in item.sizes]
                history.extend(rows_for(item, store, offers, history, when))
    return dashboard.build(items, history, site, sample=True)


if __name__ == "__main__":
    main()
