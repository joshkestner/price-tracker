# Price tracker

Household price tracker. The item list is a Google Sheet (ID in `data/config.json`);
price history is `data/history.csv`; the dashboard is built to `site/index.html`
and published as a claude.ai artifact.

- Daily scheduled run: follow `DAILY_RUN.md` exactly.
- Tests: `python -m pytest -q` (offline, no keys needed).
- Never commit secrets. `site/` is build output and is git-ignored.
- `data/history.csv` is the only copy of the price history: append to it, never rewrite or delete rows.
