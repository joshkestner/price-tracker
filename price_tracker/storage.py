"""Where items and price history live: a Google Sheet, or CSV files for local testing.

Both stores use the same two tables:
  Items   - one row per product you track (you edit this)
  History - one row per price reading (the tracker appends to this)
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

from .models import HISTORY_COLUMNS, ITEM_COLUMNS, Item


class CsvStore:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self.items_path = self.folder / "items.csv"
        self.history_path = self.folder / "history.csv"

    def load_items(self) -> list[Item]:
        with self.items_path.open(newline="") as f:
            return [Item.from_row(r) for r in csv.DictReader(f)]

    def load_history(self) -> list[dict]:
        if not self.history_path.exists():
            return []
        with self.history_path.open(newline="") as f:
            return list(csv.DictReader(f))

    def append_history(self, rows: list[dict]) -> None:
        new_file = not self.history_path.exists()
        self.folder.mkdir(parents=True, exist_ok=True)
        with self.history_path.open("a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=HISTORY_COLUMNS)
            if new_file:
                writer.writeheader()
            writer.writerows([{k: _cell(r.get(k)) for k in HISTORY_COLUMNS} for r in rows])


class SheetStore:
    """Google Sheet with tabs named "Items" and "History".

    Credentials come from GOOGLE_SERVICE_ACCOUNT_JSON (the key file's contents).
    Share the sheet with the service account's email as an Editor.
    """

    def __init__(self, sheet_id: str):
        import gspread  # only needed in sheet mode

        info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
        book = gspread.service_account_from_dict(info).open_by_key(sheet_id)
        self.items_ws = _tab(book, "Items", ITEM_COLUMNS)
        self.history_ws = _tab(book, "History", HISTORY_COLUMNS)

    def load_items(self) -> list[Item]:
        return [Item.from_row(r) for r in self.items_ws.get_all_records()]

    def load_history(self) -> list[dict]:
        return [{k: str(v) for k, v in r.items()} for r in self.history_ws.get_all_records()]

    def append_history(self, rows: list[dict]) -> None:
        if rows:
            self.history_ws.append_rows(
                [[_cell(r.get(k)) for k in HISTORY_COLUMNS] for r in rows],
                value_input_option="RAW",
            )


def _tab(book, title: str, header: list[str]):
    import gspread

    try:
        ws = book.worksheet(title)
    except gspread.WorksheetNotFound:
        ws = book.add_worksheet(title=title, rows=1000, cols=len(header))
    if not ws.row_values(1):
        ws.update([header], "A1")
    return ws


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return str(value)


def open_store(local_folder: str | None):
    if local_folder:
        return CsvStore(local_folder)
    sheet_id = os.environ.get("PRICE_TRACKER_SHEET_ID")
    if not sheet_id:
        raise SystemExit("Set PRICE_TRACKER_SHEET_ID, or pass --local FOLDER to use CSV files.")
    return SheetStore(sheet_id)
