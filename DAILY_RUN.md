# Daily price check: instructions for the scheduled Claude task

Follow these steps in order. Work from the repository root. Do not change the
code during a daily run; if something is broken, finish what you can and
explain the problem in the final summary.

Settings live in `data/config.json`:
- `sheet_id`: the Google Sheet with the item list
- `dashboard_url`: the claude.ai artifact that shows the dashboard

## 1. Get the latest code and item list

```bash
git pull --ff-only
pip install -q -r requirements.txt
```

Download the Sheet with the Google Drive connector: `download_file_content`
with `fileId` = `sheet_id` and `exportMimeType` = `text/csv`. It saves a CSV file
and tells you its path. Then:

```bash
python -m price_tracker import-items "<path of the saved CSV>"
```

If the download or the import fails, keep using the existing `data/items.csv`
and mention it in the summary.
If the import prints a `NOTE:` line (items no longer tracked) or `New in the
Sheet`, mention it in the summary too.

## 2. See today's checks

```bash
python -m price_tracker plan
```

This prints the rules and one block per check (one item at one store).

## 3. Do each check

For each check, use web search (and web fetch on the store's product page,
when there is a known URL or a search finds one) to find today's
**one-time** price for each listed size. Follow every rule from the plan:
exact product only, no subscription prices, store's own site only, honest
confidence. A page that fails to load is normal; fall back to the store's own
search-result snippets with `confidence: "medium"`, or report not found.

Write all results to one file in your scratchpad, `results.json`:

```json
{
  "results": [
    {
      "item_id": "proplan-chicken-rice",
      "store": "Amazon",
      "offers": [
        {
          "size": 35,
          "price": 74.48,
          "regular_price": null,
          "in_stock": true,
          "free_shipping": true,
          "shipping_note": "",
          "sold_by": "Amazon.com",
          "source_url": "https://www.amazon.com/dp/B001QCKS4O",
          "observed_how": "product_page",
          "confidence": "high",
          "note": ""
        }
      ],
      "not_found_reason": "",
      "error": ""
    }
  ]
}
```

- One entry per check. `store` must match the store name in the plan exactly.
- `size` is in the item's unit (the plan shows it). `price` is a number or `null`.
- `observed_how`: `product_page`, `search_result` or `other`.
- `confidence`: `high` (read on the product page today), `medium` (the store's
  own search snippet that looks current) or `low`.
- If the product isn't sold there, give `"offers": []` and a `not_found_reason`.
- If the check itself failed (all searches blocked), set `error` to a short reason.

## 4. Record and rebuild the dashboard

```bash
python -m price_tracker record "<scratchpad>/results.json"
```

This adds the readings to `data/history.csv`, marks doubtful readings, prints
the best price per item and any `** BELOW TARGET **` lines, and rebuilds
`site/index.html`.

## 5. Publish the dashboard

Update the existing artifact at `dashboard_url`: read it first with the
Artifact tool (`action: "read"`, `url` = `dashboard_url`), then publish
`site/index.html` with that same `url`. If `dashboard_url` is empty, publish
`site/index.html` as a new artifact (title "Price Tracker", icon "chart"),
then write its URL into `data/config.json`.

## 6. Save the history

```bash
git add data/history.csv data/items.csv data/config.json
git commit -m "Price check $(date -u +%Y-%m-%d)"
git push origin main
```

If the push is rejected because the remote moved, `git pull --rebase` and push again once.

## 7. Final summary

End with a short summary for the owner, who reads it on their phone:
- **First line:** any item at or below its target ("Dog food is $1.58/lb at
  Chewy, below your $1.65 target"), or "No sales today".
- The best current price per item, with the store.
- Any store that failed or needed a look, in one line.
- The dashboard link.
