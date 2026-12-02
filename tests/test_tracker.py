"""Offline tests: no API key or Google account needed."""

import csv
import json
import shutil
from pathlib import Path

import pytest

from price_tracker import dashboard
from price_tracker.checker import REPORT_TOOL, CheckError, build_prompt
from price_tracker.models import Item, Offer, StoreReport
from price_tracker.storage import CsvStore
from price_tracker.tracker import classify, rows_for, run

DATA = Path(__file__).resolve().parent.parent / "data"


def _dog_food_only(dest: Path) -> None:
    """Tests use the dog-food row only, so adding items to data/ never breaks them."""
    with (DATA / "items.csv").open(newline="") as f:
        reader = csv.DictReader(f)
        rows = [r for r in reader if r["id"] == "proplan-chicken-rice"]
        fields = reader.fieldnames
    with dest.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


@pytest.fixture
def store(tmp_path):
    _dog_food_only(tmp_path / "items.csv")
    return CsvStore(tmp_path)


class FakeChecker:
    def __init__(self, prices: dict[str, float | None], fail: set[str] = frozenset()):
        self.prices, self.fail = prices, fail

    def check(self, item, store):
        if store in self.fail:
            raise CheckError("site blocked")
        per_unit = self.prices.get(store)
        return StoreReport(offers=[
            Offer(size=s, price=None if per_unit is None else round(per_unit * s, 2),
                  in_stock=True, free_shipping=True, confidence="high", observed_how="product_page")
            for s in item.sizes
        ])


def test_item_row_parsing(store):
    (item,) = store.load_items()
    assert item.sizes == [35.0, 47.0]
    assert item.stores[0] == "Amazon" and len(item.stores) == 6
    assert item.target_per_unit == 1.65
    assert item.urls["PetSmart"].startswith("https://www.petsmart.com/")
    assert "Beef & Rice" in item.match_notes


def test_prompt_asks_for_one_time_price_and_known_url(store):
    (item,) = store.load_items()
    prompt = build_prompt(item, "PetSmart")
    assert "35 lb and 47 lb" in prompt and "petsmart.com" in prompt
    assert "petsmart.com" not in build_prompt(item, "Chewy")


def test_report_tool_schema_is_strict():
    schema = REPORT_TOOL["input_schema"]
    offer = schema["properties"]["offers"]["items"]
    assert REPORT_TOOL["strict"] is True
    assert set(offer["required"]) == set(offer["properties"])
    assert offer["additionalProperties"] is False


def test_run_records_rows_and_survives_a_failed_store(store):
    prices = {"Amazon": 2.05, "Chewy": 2.13, "PetSmart": 2.14, "Walmart": 2.14, "Pet Supermarket": 1.56}
    rows = run(store, FakeChecker(prices, fail={"Petsense"}), log=lambda *a, **k: None)
    assert len(rows) == 12
    by_store = {r["store"]: r["status"] for r in rows}
    assert by_store["Petsense"] == "error"
    assert by_store["Amazon"] == "ok"
    with store.history_path.open() as f:
        saved = list(csv.DictReader(f))
    assert len(saved) == 12 and saved[0]["free_shipping"] == "yes"


def test_outlier_is_marked_suspect_not_a_sale():
    history = [{"item_id": "x", "status": "ok", "per_unit": "2.10"}] * 5
    item = Item(id="x", name="x", sizes=[35], stores=["Amazon"], target_per_unit=1.65)
    offer = Offer(size=35, price=20.0, confidence="high")  # $0.57/lb: likely a misread
    (row,) = rows_for(item, "Amazon", [offer], history, "2026-12-02T00:00:00Z")
    assert row["status"] == "suspect"
    assert classify(Offer(size=35, price=60.0, confidence="low"), 1.71, 2.1)[0] == "suspect"
    assert classify(Offer(size=35, price=None), None, 2.1)[0] == "unavailable"


def test_dashboard_flags_sale_and_escapes_data(store, tmp_path):
    (item,) = store.load_items()
    hist = []
    for store_name, per_unit in [("Amazon", 2.05), ("Pet Supermarket", 1.56)]:
        offers = [Offer(size=s, price=round(per_unit * s, 2), confidence="high") for s in item.sizes]
        hist += rows_for(item, store_name, offers, [], "2026-12-02T13:00:00Z")
    hist[0]["note"] = "</script><script>alert(1)</script>"
    hist[0]["source_url"] = "javascript:alert(1)"

    summary = dashboard.summarize([item], hist)[0]
    assert summary["on_sale"] is True
    assert summary["best"]["store"] == "Pet Supermarket"
    assert all(not c["url"].startswith("javascript") for c in summary["current"])

    html = dashboard.build([item], hist, tmp_path / "site").read_text()
    payload = html.split('id="data">', 1)[1].split("</script>", 1)[0]
    assert json.loads(payload)["items"][0]["on_sale"] is True


# --- ClaudeChecker loop, with a fake API client ---------------------------------
from types import SimpleNamespace as NS

from price_tracker.checker import ClaudeChecker


class FakeClient:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def _report_block():
    return NS(type="tool_use", name="report_prices", input={
        "offers": [{"size": 35, "price": 74.48, "regular_price": None, "in_stock": True,
                    "free_shipping": True, "shipping_note": "", "sold_by": "Amazon.com",
                    "source_url": "https://www.amazon.com/dp/B001QCKS4O", "observed_how": "product_page",
                    "confidence": "high", "note": ""}],
        "not_found_reason": ""})


def _item():
    return Item(id="x", name="Dog food", sizes=[35], stores=["Amazon"])


def test_checker_resumes_after_pause_turn_then_reads_report():
    client = FakeClient([
        NS(stop_reason="pause_turn", content=[NS(type="server_tool_use", name="web_search")]),
        NS(stop_reason="tool_use", content=[_report_block()]),
    ])
    report = ClaudeChecker(client).check(_item(), "Amazon")
    assert report.offers[0].price == 74.48
    second = client.calls[1]
    assert second["messages"][-1]["role"] == "assistant"  # resumed, no extra "continue" message
    assert second["fallbacks"] == "default" and second["model"] == "claude-opus-5-5"


def test_checker_nudges_once_then_gives_up():
    text_only = NS(stop_reason="end_turn", content=[NS(type="text", text="I found it")])
    client = FakeClient([text_only, text_only])
    with pytest.raises(CheckError):
        ClaudeChecker(client).check(_item(), "Amazon")
    assert len(client.calls) == 2


def test_checker_refusal_is_a_check_error():
    client = FakeClient([NS(stop_reason="refusal", content=[])])
    with pytest.raises(CheckError):
        ClaudeChecker(client).check(_item(), "Amazon")


# --- scheduled-task commands ----------------------------------------------------
from price_tracker.__main__ import import_items, record


def test_import_items_accepts_sheet_export_and_rejects_broken_lists(tmp_path):
    good = tmp_path / "sheet.csv"
    _dog_food_only(good)
    import_items(good, tmp_path / "out")
    assert CsvStore(tmp_path / "out").load_items()[0].sizes == [35.0, 47.0]

    bad = tmp_path / "bad.csv"
    bad.write_text("id,name,sizes,unit,stores\nx,Thing,,each,Target\n")
    with pytest.raises(SystemExit):
        import_items(bad, tmp_path / "out2")
    assert not (tmp_path / "out2" / "items.csv").exists()


def test_record_turns_results_into_history(store, tmp_path, capsys):
    results = {"results": [
        {"item_id": "proplan-chicken-rice", "store": "Chewy",
         "offers": [{"size": 35, "price": 55.0, "confidence": "high", "observed_how": "product_page"},
                    {"size": 47, "price": 96.0, "confidence": "medium", "observed_how": "search_result"}],
         "not_found_reason": "", "error": ""},
        {"item_id": "proplan-chicken-rice", "store": "Petsense", "offers": [], "error": "site blocked"},
        {"item_id": "no-such-item", "store": "Amazon", "offers": []},
    ]}
    f = tmp_path / "results.json"
    f.write_text(json.dumps(results))
    record(store, f)
    hist = store.load_history()
    assert len(hist) == 4
    assert {r["status"] for r in hist if r["store"] == "Petsense"} == {"error"}
    assert "BELOW TARGET" in capsys.readouterr().out  # 55/35 = $1.57/lb < $1.65
