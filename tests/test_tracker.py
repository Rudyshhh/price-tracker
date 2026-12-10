"""Offline tests: parsing uses saved pages from the site, storage uses in-memory SQLite."""
from pathlib import Path

import pytest

from price_tracker import export, scraper, store
from price_tracker.scraper import Product

FIX = Path(__file__).parent / "fixtures"
HOME = "https://books.toscrape.com/"
CAT = "https://books.toscrape.com/catalogue/category/books/mystery_3/index.html"


def read(name):
    return (FIX / name).read_text(encoding="utf-8")


def test_categories():
    cats = scraper.parse_categories(read("home.html"), HOME)
    assert len(cats) == 50
    assert cats[0] == ("Travel", "https://books.toscrape.com/catalogue/category/books/travel_2/index.html")


def test_listing_page_one():
    items, nxt = scraper.parse_listing(read("mystery_page1.html"), CAT, "Mystery")
    assert len(items) == 20
    first = items[0]
    assert first.title == "Sharp Objects"
    assert first.id == "sharp-objects_997"
    assert first.price == 47.82
    assert first.rating == 4
    assert first.in_stock is True
    assert first.url == "https://books.toscrape.com/catalogue/sharp-objects_997/index.html"
    assert nxt == "https://books.toscrape.com/catalogue/category/books/mystery_3/page-2.html"


def test_listing_last_page_has_no_next():
    items, nxt = scraper.parse_listing(read("mystery_page2.html"), CAT.replace("index", "page-2"), "Mystery")
    assert len(items) == 12 and nxt is None


@pytest.mark.parametrize("text,value", [("£51.77", 51.77), ("Â£51.77", 51.77), ("1,234.50", 1234.5)])
def test_parse_price(text, value):
    assert scraper.parse_price(text) == value


def test_parse_price_rejects_garbage():
    with pytest.raises(ValueError):
        scraper.parse_price("free")


class FakeSession:
    pages = {HOME: "home.html", CAT: "mystery_page1.html",
             CAT.replace("index", "page-2"): "mystery_page2.html"}

    def get(self, url, timeout=None):
        outer = self

        class R:
            encoding = None
            text = read(outer.pages[url])

            def raise_for_status(self):
                pass
        return R()


def test_crawl_follows_pagination(monkeypatch):
    monkeypatch.setattr(scraper, "parse_categories", lambda html, url: [("Mystery", CAT)])
    items = scraper.crawl(delay=0, session=FakeSession())
    assert len(items) == 32  # site reports 32 mystery books
    assert len({p.id for p in items}) == 32


def make(pid, price, stock=True):
    return Product(pid, f"Book {pid}", "Test", price, 3, stock, f"https://x/{pid}", "")


def test_changes_between_runs():
    con = store.connect(":memory:")
    store.save_run(con, [make("a", 10.0), make("b", 20.0), make("c", 30.0), make("d", 5.0, stock=False)])
    store.save_run(con, [make("a", 8.0), make("b", 22.0), make("d", 5.0, stock=True), make("e", 12.0)])
    new, old = store.last_two_runs(con)
    ch = {(c["id"], c["type"]): c for c in store.changes(con, new, old)}
    assert ch[("a", "drop")]["pct"] == -20.0
    assert ch[("b", "rise")]["pct"] == 10.0
    assert ("d", "back_in_stock") in ch
    assert ("e", "new") in ch
    assert ("c", "removed") in ch
    assert len(ch) == 5


def test_alert_threshold_filters_small_moves():
    con = store.connect(":memory:")
    store.save_run(con, [make("a", 100.0), make("b", 100.0)])
    store.save_run(con, [make("a", 99.0), make("b", 80.0)])
    new, old = store.last_two_runs(con)
    assert [c["id"] for c in store.changes(con, new, old, min_pct=5)] == ["b"]


def test_first_run_has_no_changes():
    con = store.connect(":memory:")
    store.save_run(con, [make("a", 1.0)])
    new, old = store.last_two_runs(con)
    assert old is None and store.changes(con, new, old) == []


def test_exports(tmp_path):
    con = store.connect(":memory:")
    rid = store.save_run(con, [make("a", 10.0), make("b", 30.0, stock=False)])
    rows = store.latest(con, rid)
    export.write_csv(rows, tmp_path / "p.csv")
    export.write_excel(rows, [], tmp_path / "p.xlsx")
    export.write_dashboard_json(rows, [], store.history(con), {"run_id": rid}, tmp_path / "d")
    assert (tmp_path / "p.csv").read_text(encoding="utf-8").count("\n") == 3
    assert (tmp_path / "p.xlsx").stat().st_size > 0
    s = export.summary(rows)
    assert s["products"] == 2 and s["avg_price"] == 20.0 and s["in_stock"] == 1
