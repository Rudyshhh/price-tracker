"""SQLite storage: one row per product, one snapshot per product per run."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Iterable

from .scraper import Product

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    product_count INTEGER
);
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    url TEXT NOT NULL,
    image TEXT
);
CREATE TABLE IF NOT EXISTS snapshots (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    product_id TEXT NOT NULL REFERENCES products(id),
    price REAL NOT NULL,
    rating INTEGER NOT NULL,
    in_stock INTEGER NOT NULL,
    PRIMARY KEY (run_id, product_id)
);
"""


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def save_run(con: sqlite3.Connection, products: Iterable[Product], started_at: str | None = None) -> int:
    """Store one crawl as a run. Returns the run id."""
    products = list(products)
    with con:
        cur = con.execute("INSERT INTO runs(started_at) VALUES (?)", (started_at or now(),))
        run_id = cur.lastrowid
        con.executemany(
            """INSERT INTO products(id, title, category, url, image) VALUES (?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET title=excluded.title, category=excluded.category,
               url=excluded.url, image=excluded.image""",
            [(p.id, p.title, p.category, p.url, p.image) for p in products])
        con.executemany(
            "INSERT INTO snapshots(run_id, product_id, price, rating, in_stock) VALUES (?,?,?,?,?)",
            [(run_id, p.id, p.price, p.rating, int(p.in_stock)) for p in products])
        con.execute("UPDATE runs SET finished_at=?, product_count=? WHERE id=?",
                    (now(), len(products), run_id))
    return run_id


def last_two_runs(con: sqlite3.Connection) -> tuple[int | None, int | None]:
    ids = [r[0] for r in con.execute("SELECT id FROM runs ORDER BY id DESC LIMIT 2")]
    return (ids[0] if ids else None, ids[1] if len(ids) > 1 else None)


def latest(con: sqlite3.Connection, run_id: int) -> list[dict]:
    rows = con.execute(
        """SELECT p.id, p.title, p.category, p.url, p.image, s.price, s.rating, s.in_stock
           FROM snapshots s JOIN products p ON p.id = s.product_id
           WHERE s.run_id = ? ORDER BY p.category, p.title""", (run_id,))
    return [dict(r) | {"in_stock": bool(r["in_stock"])} for r in rows]


def changes(con: sqlite3.Connection, new_run: int, old_run: int | None, min_pct: float = 0.0) -> list[dict]:
    """Compare two runs: price moves, stock changes, new and removed products."""
    if old_run is None:
        return []
    new = {r["id"]: r for r in latest(con, new_run)}
    old = {r["id"]: r for r in latest(con, old_run)}
    out = []
    for pid, n in new.items():
        o = old.get(pid)
        if o is None:
            out.append({"id": pid, "title": n["title"], "category": n["category"], "type": "new",
                        "old_price": None, "new_price": n["price"], "pct": None})
            continue
        if n["price"] != o["price"]:
            pct = (n["price"] - o["price"]) / o["price"] * 100
            if abs(pct) >= min_pct:
                out.append({"id": pid, "title": n["title"], "category": n["category"],
                            "type": "drop" if pct < 0 else "rise",
                            "old_price": o["price"], "new_price": n["price"], "pct": round(pct, 2)})
        if n["in_stock"] != o["in_stock"]:
            out.append({"id": pid, "title": n["title"], "category": n["category"],
                        "type": "back_in_stock" if n["in_stock"] else "out_of_stock",
                        "old_price": o["price"], "new_price": n["price"], "pct": None})
    for pid, o in old.items():
        if pid not in new:
            out.append({"id": pid, "title": o["title"], "category": o["category"], "type": "removed",
                        "old_price": o["price"], "new_price": None, "pct": None})
    order = {"drop": 0, "rise": 1, "back_in_stock": 2, "out_of_stock": 3, "new": 4, "removed": 5}
    return sorted(out, key=lambda c: (order[c["type"]], c["pct"] if c["pct"] is not None else 0))


def history(con: sqlite3.Connection) -> list[dict]:
    """Per-run summary for trend charts."""
    rows = con.execute(
        """SELECT r.id, r.started_at, COUNT(s.product_id) AS products, ROUND(AVG(s.price), 2) AS avg_price,
                  SUM(s.in_stock) AS in_stock
           FROM runs r JOIN snapshots s ON s.run_id = r.id GROUP BY r.id ORDER BY r.id""")
    return [dict(r) for r in rows]
