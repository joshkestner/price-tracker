# Price Tracker

Checks prices for things you buy often, once a day, at the stores you choose.
Compares price per unit (per lb, oz, roll, count...) and flags anything at or
below your target price.

- **Item list:** the Google Sheet "Price Tracker Items" in your Drive
  (ID in `data/config.json`). Add a row to track something new.
- **Daily check:** a scheduled Claude task runs every morning and follows
  [`DAILY_RUN.md`](DAILY_RUN.md). It uses your Claude plan, so there is no
  separate API bill.
- **History:** `data/history.csv` in this repo, one row per price reading,
  committed after each run.
- **Dashboard:** a private claude.ai page, refreshed after each run
  (URL in `data/config.json`).

Readings that look doubtful (low confidence, conflicting listings, or far from
the usual price) are kept but shown as "Needs a look", and never count as a sale.

## Adding an item

Add a row to the Sheet:

| column | example | meaning |
|---|---|---|
| `id` | `bounty-paper-towels` | short unique name, no spaces |
| `name` | `Bounty Select-A-Size Paper Towels, Double Rolls` | what to search for |
| `match_notes` | `White, not print. Double rolls only.` | how to tell the exact product from look-alikes |
| `sizes` | `12, 16` | package sizes to price, in `unit`s |
| `unit` | `roll` | lb, oz, fl oz, count, roll, load... |
| `stores` | `Amazon,Target,Costco` | stores to check, comma-separated |
| `target_per_unit` | `0.95` | flag any price per unit at or below this (optional) |
| `urls` | `Target=https://...; Amazon=https://...` | known product pages (optional, helps accuracy) |
| `active` | `yes` | `no` pauses the item |

Each item × store is one check, so keep the store list to places you'd buy from.

## Local commands

```bash
pip install -r requirements.txt
python -m pytest -q                              # offline tests
python -m price_tracker plan                     # today's checks
python -m price_tracker record results.json      # add readings, rebuild site/index.html
python -m price_tracker demo                     # dashboard with made-up data
```

## Optional: API mode

`python -m price_tracker run` and `.github/workflows/track-prices.yml` do the same
check through the Anthropic API instead of a scheduled Claude task. That is
billed separately from a Claude plan (roughly $0.20–0.35 per check on Claude
Opus 5.5), and needs `ANTHROPIC_API_KEY`, a Google service account
(`GOOGLE_SERVICE_ACCOUNT_JSON`) and `PRICE_TRACKER_SHEET_ID`.
