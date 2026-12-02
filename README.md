# Price Tracker

Checks prices for things you buy often, at several stores, once a day. Charts
price per pound over time and shows when a price falls below your target.

- **Your list** lives in a Google Sheet (tab `Items`). The tracker adds every
  reading to tab `History`.
- **Price lookups** use Claude with web search and web fetch: for each item and
  store it finds the store's product page, reads the one-time price (it ignores
  Subscribe & Save and Autoship), and reports it in a fixed format.
- **The dashboard** is one HTML page, rebuilt after each run and published with
  GitHub Pages.
- **It runs daily on GitHub Actions**, so your computer doesn't need to be on.

Readings that look wrong (far from the usual price, or low confidence) are kept
but marked "Needs a look" and never count as a sale.

## Try it locally

```bash
pip install -r requirements.txt
python -m price_tracker demo            # dashboard with made-up data -> site/index.html
python -m pytest -q                     # offline tests
```

A real check without Google, using `data/items.csv` and writing `data/history.csv`:

```bash
export ANTHROPIC_API_KEY=...            # from console.anthropic.com
python -m price_tracker run --local data
```

## Set up the daily run

1. **Google Sheet.** Create a sheet with a tab named `Items` and paste in the
   header row and dog-food row from `data/items.csv`. Copy the sheet ID from its
   URL (`docs.google.com/spreadsheets/d/<ID>/edit`).
2. **Google service account** (lets the tracker edit that one sheet):
   in Google Cloud Console, create a project, enable the *Google Sheets API*,
   create a service account, and download a JSON key. Share your sheet with the
   service account's email as **Editor**.
3. **GitHub repository.** Push this folder to a new repo, then under
   *Settings → Secrets and variables → Actions* add:
   - secret `ANTHROPIC_API_KEY`
   - secret `GOOGLE_SERVICE_ACCOUNT_JSON`: the whole contents of the key file
   - variable `PRICE_TRACKER_SHEET_ID`
4. **GitHub Pages.** *Settings → Pages → Source: GitHub Actions.*
5. Open *Actions → Track prices → Run workflow* for a first run. The dashboard
   link appears on the run's summary page.

> The GitHub Pages site is publicly reachable by anyone who has the link. It shows
> only product names and prices, but don't add items you'd rather keep private.

## The Items tab

| column | example | meaning |
|---|---|---|
| `id` | `proplan-chicken-rice` | short unique name |
| `name` | `Purina Pro Plan … Chicken & Rice` | what to search for |
| `match_notes` | `NOT Beef & Rice, Large Breed…` | how to tell the exact product from look-alikes |
| `sizes_lb` | `35,47` | sizes to price; the dashboard compares by $/lb |
| `stores` | `Amazon,Chewy,PetSmart,…` | stores to check |
| `target_per_lb` | `1.65` | the dashboard flags any price at or below this |
| `urls` | `PetSmart=https://…; Amazon=https://…` | optional known product pages |
| `active` | `yes` | `no` pauses an item |

## Cost

Each item × store is one Claude request that runs several web searches and
reads a page or two. Rough estimate on the default model, Claude Opus 5.5:
**$0.20–$0.35 per request**, so about **$1–2 a day** for one item at 6 stores.
Check your real spend in the Anthropic Console after a few runs.

To spend less:
- add the repository variable `PRICE_TRACKER_MODEL` = `claude-sonnet-5-5`
  (about half the price) or `claude-haiku-5-5` (much cheaper; test its accuracy first);
- check fewer stores, or
- run every few days: change the cron line to e.g. `"23 14 * * 1,4"` (Mon and Thu).

Refusal fallback is enabled (`fallbacks: "default"`): if a request is declined
by a safety classifier, the API retries it on a fallback model automatically.
