# Book price tracker

An automated scraper that collects the price, star rating and stock status of every book on [books.toscrape.com](https://books.toscrape.com), a site built for scraping practice. It runs every day on GitHub Actions, keeps a dated history in SQLite, flags price and stock changes, and publishes CSV, Excel and a live dashboard.

**Live dashboard:** https://rudyshhh.github.io/price-tracker/

| | |
|---|---|
| Products tracked | 1,000 across 50 categories |
| Full crawl | about 60 seconds, ~70 polite requests |
| Outputs | SQLite history, CSV, formatted Excel, dashboard JSON, optional Google Sheets |
| Schedule | daily at 05:30 UTC via GitHub Actions |
| Tests | 12 offline tests on saved pages, no network needed |

## What it does

1. **Crawls politely**: walks every category and follows pagination, waits between requests, retries with back-off on errors and 429/5xx responses, and sends a clear user agent.
2. **Parses and cleans**: title, price, rating (1–5), stock status, product URL and image, de-duplicated by product id.
3. **Stores history**: every run becomes a dated snapshot in `data/prices.db`.
4. **Detects changes** against the previous run: price drops and rises (with an optional % threshold), out of stock / back in stock, new and removed products.
5. **Exports**:
   - `exports/latest_prices.csv`
   - `exports/prices.xlsx` with "Latest prices" and "Changes" sheets, styled headers, filters and frozen panes
   - `docs/data/*.json` for the dashboard in `docs/`
   - Google Sheets, when credentials are provided (see below)

## Run it

```bash
pip install -r requirements.txt
python -m price_tracker                     # full crawl
python -m price_tracker --max-categories 3  # quick test run
python -m price_tracker --alert-pct 5       # only report price moves of 5% or more
python -m pytest -q                         # tests
```

Options: `--db`, `--out`, `--exports`, `--delay`, `--max-categories`, `--alert-pct`.

## Google Sheets (optional)

Install `gspread`, create a Google service account, share your sheet with its email, then set:

- `GOOGLE_SERVICE_ACCOUNT_JSON`: the service account key JSON
- `SHEET_ID`: the ID from the sheet's URL

On GitHub, add both as repository secrets and the daily workflow will update the sheet too. Without them, this step is skipped.

## Project layout

```
price_tracker/
  scraper.py   crawling, retries, HTML parsing
  store.py     SQLite schema, runs, snapshots, change detection
  export.py    CSV, Excel, dashboard JSON, Google Sheets
  __main__.py  command line
tests/         offline tests with saved pages
docs/          dashboard served by GitHub Pages
.github/workflows/daily.yml
```

## Adapting it to another site

Only `scraper.py` is site-specific: change `parse_categories` and `parse_listing` to the new site's HTML. Storage, change detection, exports, scheduling and the dashboard work unchanged. Before scraping any site, check its terms of service and robots.txt.

---

Built by Rudraksh M. Need a scraper, price monitor or data pipeline? [Hire me on Upwork](https://www.upwork.com/freelancers/~0136938c76d5194701).
