"""Exports: CSV, a formatted Excel workbook, JSON for the dashboard, optional Google Sheets."""
from __future__ import annotations

import csv
import json
import logging
import os
from collections import defaultdict
from pathlib import Path

log = logging.getLogger(__name__)
FIELDS = ["id", "title", "category", "price", "rating", "in_stock", "url"]


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def write_excel(rows: list[dict], changes: list[dict], path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Latest prices"
    head = ["Title", "Category", "Price (GBP)", "Rating", "In stock", "URL"]
    ws.append(head)
    for r in rows:
        ws.append([r["title"], r["category"], r["price"], r["rating"], "Yes" if r["in_stock"] else "No", r["url"]])
    ch = wb.create_sheet("Changes")
    ch.append(["Type", "Title", "Category", "Old price", "New price", "Change %"])
    for c in changes:
        ch.append([c["type"], c["title"], c["category"], c["old_price"], c["new_price"], c["pct"]])
    bold, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E79")
    for sheet in (ws, ch):
        for cell in sheet[1]:
            cell.font, cell.fill = bold, fill
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for i, col in enumerate(sheet.columns, 1):
            width = max(len(str(c.value or "")) for c in col)
            sheet.column_dimensions[get_column_letter(i)].width = min(max(10, width + 2), 60)
    for row in ws.iter_rows(min_row=2, min_col=3, max_col=3):
        row[0].number_format = "£#,##0.00"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def summary(rows: list[dict]) -> dict:
    prices = sorted(r["price"] for r in rows)
    n = len(prices)
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r["price"])
    by_rating = defaultdict(list)
    for r in rows:
        by_rating[r["rating"]].append(r["price"])
    return {
        "products": n,
        "categories": len(by_cat),
        "avg_price": round(sum(prices) / n, 2) if n else 0,
        "median_price": round(prices[n // 2], 2) if n else 0,
        "min_price": prices[0] if n else 0,
        "max_price": prices[-1] if n else 0,
        "in_stock": sum(1 for r in rows if r["in_stock"]),
        "by_category": sorted(
            [{"category": c, "count": len(v), "avg_price": round(sum(v) / len(v), 2)} for c, v in by_cat.items()],
            key=lambda x: -x["count"]),
        "by_rating": [{"rating": k, "count": len(v), "avg_price": round(sum(v) / len(v), 2)}
                      for k, v in sorted(by_rating.items())],
    }


def write_dashboard_json(rows, changes, hist, run_meta, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {"run": run_meta, "summary": summary(rows), "changes": changes, "history": hist}
    (out_dir / "summary.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    slim = [{k: r[k] for k in ("title", "category", "price", "rating", "in_stock", "url")} for r in rows]
    (out_dir / "products.json").write_text(json.dumps(slim, separators=(",", ":")), encoding="utf-8")


def push_google_sheet(rows: list[dict], changes: list[dict]) -> bool:
    """Optional: push to Google Sheets when GOOGLE_SERVICE_ACCOUNT_JSON and SHEET_ID are set."""
    creds, sheet_id = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON"), os.environ.get("SHEET_ID")
    if not (creds and sheet_id):
        log.info("Google Sheets not configured; skipping")
        return False
    import gspread  # optional dependency

    gc = gspread.service_account_from_dict(json.loads(creds))
    sh = gc.open_by_key(sheet_id)
    for title, head, data in (
        ("Latest prices", FIELDS, [[r[f] for f in FIELDS] for r in rows]),
        ("Changes", ["type", "title", "category", "old_price", "new_price", "pct"],
         [[c[k] for k in ("type", "title", "category", "old_price", "new_price", "pct")] for c in changes]),
    ):
        try:
            ws = sh.worksheet(title)
            ws.clear()
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(title, rows=len(data) + 10, cols=len(head))
        ws.update([head] + data)
    log.info("pushed %d rows to Google Sheets", len(rows))
    return True
