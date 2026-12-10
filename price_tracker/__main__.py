"""Command line: python -m price_tracker [--db data/prices.db] [--out docs/data]"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from . import export, scraper, store


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Track book prices on books.toscrape.com")
    ap.add_argument("--db", default="data/prices.db", help="SQLite database path")
    ap.add_argument("--out", default="docs/data", help="folder for dashboard JSON")
    ap.add_argument("--exports", default="exports", help="folder for CSV and Excel files")
    ap.add_argument("--delay", type=float, default=0.3, help="seconds between requests")
    ap.add_argument("--max-categories", type=int, default=None, help="limit categories (quick test)")
    ap.add_argument("--alert-pct", type=float, default=0.0, help="only report price moves at least this big")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    t0 = time.time()
    started = store.now()
    products = scraper.crawl(delay=args.delay, max_categories=args.max_categories)
    if not products:
        logging.error("no products scraped; leaving previous data untouched")
        return 1

    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    con = store.connect(args.db)
    run_id = store.save_run(con, products, started)
    new, old = store.last_two_runs(con)
    rows = store.latest(con, new)
    changes = store.changes(con, new, old, args.alert_pct)
    hist = store.history(con)
    meta = {"run_id": run_id, "started_at": started, "seconds": round(time.time() - t0, 1),
            "compared_with_run": old}

    exp = Path(args.exports)
    export.write_csv(rows, exp / "latest_prices.csv")
    export.write_excel(rows, changes, exp / "prices.xlsx")
    export.write_dashboard_json(rows, changes, hist, meta, Path(args.out))
    export.push_google_sheet(rows, changes)

    kinds = {}
    for c in changes:
        kinds[c["type"]] = kinds.get(c["type"], 0) + 1
    logging.info("run %s: %d products in %.0fs; changes vs run %s: %s",
                 run_id, len(rows), meta["seconds"], old, kinds or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
