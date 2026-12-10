"""Polite crawler for books.toscrape.com, a site built for scraping practice.

Walks every category, follows pagination, and returns one record per product.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, asdict
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://books.toscrape.com/"
USER_AGENT = "price-tracker-portfolio/1.0 (+https://github.com/Rudyshhh/price-tracker)"
RATINGS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}
PRICE_RE = re.compile(r"(\d+(?:\.\d+)?)")
ID_RE = re.compile(r"catalogue/([^/]+)/index\.html")

log = logging.getLogger(__name__)


@dataclass
class Product:
    id: str
    title: str
    category: str
    price: float
    rating: int
    in_stock: bool
    url: str
    image: str

    def to_dict(self) -> dict:
        return asdict(self)


def make_session(retries: int = 3, backoff: float = 0.5) -> requests.Session:
    """HTTP session with retries on connection errors and 429/5xx responses."""
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=retries, backoff_factor=backoff,
                  status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=("GET",))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    return s


def fetch(session: requests.Session, url: str, timeout: float = 20) -> str:
    resp = session.get(url, timeout=timeout)
    resp.raise_for_status()
    resp.encoding = "utf-8"  # the site sends UTF-8 but no charset header
    return resp.text


def parse_categories(html: str, page_url: str) -> list[tuple[str, str]]:
    """Return (name, absolute url) for every category in the sidebar."""
    soup = BeautifulSoup(html, "html.parser")
    links = soup.select("div.side_categories ul li ul li a")
    return [(a.get_text(strip=True), urljoin(page_url, a["href"])) for a in links]


def parse_price(text: str) -> float:
    m = PRICE_RE.search(text.replace(",", ""))
    if not m:
        raise ValueError(f"no price in {text!r}")
    return float(m.group(1))


def parse_listing(html: str, page_url: str, category: str) -> tuple[list[Product], str | None]:
    """Parse one listing page. Returns the products and the next page url (or None)."""
    soup = BeautifulSoup(html, "html.parser")
    products = []
    for pod in soup.select("article.product_pod"):
        link = pod.select_one("h3 a")
        url = urljoin(page_url, link["href"])
        m = ID_RE.search(url)
        rating_el = pod.select_one("p.star-rating")
        rating_word = next((c for c in rating_el.get("class", []) if c in RATINGS), None) if rating_el else None
        img = pod.select_one("img")
        products.append(Product(
            id=m.group(1) if m else url,
            title=link.get("title") or link.get_text(strip=True),
            category=category,
            price=parse_price(pod.select_one("p.price_color").get_text()),
            rating=RATINGS.get(rating_word, 0),
            in_stock="in stock" in pod.select_one("p.availability").get_text(" ", strip=True).lower(),
            url=url,
            image=urljoin(page_url, img["src"]) if img else "",
        ))
    nxt = soup.select_one("li.next a")
    return products, (urljoin(page_url, nxt["href"]) if nxt else None)


def crawl(base_url: str = BASE_URL, delay: float = 0.3, max_categories: int | None = None,
          session: requests.Session | None = None) -> list[Product]:
    """Crawl all categories and their pages. Deduplicates products by id."""
    session = session or make_session()
    cats = parse_categories(fetch(session, base_url), base_url)
    if max_categories:
        cats = cats[:max_categories]
    seen: dict[str, Product] = {}
    for i, (name, url) in enumerate(cats, 1):
        page = url
        while page:
            items, page = parse_listing(fetch(session, page), page, name)
            for p in items:
                seen.setdefault(p.id, p)
            time.sleep(delay)
        log.info("category %d/%d %s: %d products so far", i, len(cats), name, len(seen))
    return list(seen.values())
