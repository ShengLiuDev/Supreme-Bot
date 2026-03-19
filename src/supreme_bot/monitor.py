from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime, timezone
from typing import Dict, List, Optional

from playwright.async_api import Browser, BrowserContext, Playwright

from models import Product
from stealth import apply_stealth

log = logging.getLogger(__name__)

SUPREME_BASE = "https://us.supreme.com"
JITTER_MIN = 1.5
JITTER_MAX = 3.0
PRE_DROP_LEAD = 1.3


def _matches_keywords(title: str, keywords: List[str]) -> bool:
    title_lower = title.lower()
    return all(kw in title_lower for kw in keywords)


def _matches_color(display_string: str, colors: List[str]) -> bool:
    """True if display_string (case-insensitive) contains at least one of the given colors."""
    if not colors:
        return True
    s = display_string.lower()
    return any(c.strip().lower() in s for c in colors if c.strip())


class ProductMonitor:
    def __init__(
        self,
        playwright: Playwright,
        category: str,
        keywords: List[str],
        drop_time: datetime,
        proxy: Optional[Dict[str, str]] = None,
        headless: bool = True,
        dry_run: bool = False,
        colors: Optional[List[str]] = None,
    ) -> None:
        self._pw = playwright
        self._category = category
        self._keywords = keywords
        self._drop_time = drop_time
        self._proxy = proxy
        self._headless = headless
        self._dry_run = dry_run
        self._colors = colors or []

        self._found_products: List[Product] = []
        self._event = asyncio.Event()

    @property
    def event(self) -> asyncio.Event:
        return self._event

    @property
    def products(self) -> List[Product]:
        return list(self._found_products)

    async def _create_context(self, browser: Browser) -> BrowserContext:
        device = self._pw.devices["iPhone 14 Pro Max"]
        ctx_kwargs: dict = {**device}
        if self._proxy:
            ctx_kwargs["proxy"] = self._proxy
        return await browser.new_context(**ctx_kwargs)

    async def _wait_for_drop(self) -> None:
        if self._dry_run:
            log.info("DRY RUN: skipping drop-time wait, polling immediately")
            return
        now = datetime.now(timezone.utc)
        drop_utc = self._drop_time.astimezone(timezone.utc)
        start_at = drop_utc.timestamp() - PRE_DROP_LEAD
        delta = start_at - now.timestamp()
        if delta > 0:
            log.info(
                "Sleeping %.1f s until %.1fs before drop at %s",
                delta,
                PRE_DROP_LEAD,
                self._drop_time.isoformat(),
            )
            await asyncio.sleep(delta)

    async def _scrape_page(self, page) -> List[Product]:
        url = f"{SUPREME_BASE}/collections/{self._category}"
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)

        # Wait for JS to render the product grid
        try:
            await page.wait_for_load_state("networkidle", timeout=15_000)
        except Exception:
            pass

        products: List[Product] = []
        cards = await page.query_selector_all('a[href*="/products/"]')

        seen_urls: set[str] = set()
        for card in cards:
            href = await card.get_attribute("href") or ""
            title_el = await card.query_selector("span, h2, h3, p")
            title = (await title_el.inner_text()).strip() if title_el else ""
            if not title:
                title = (await card.inner_text()).strip()
            img = await card.query_selector("img")
            raw_alt = await img.get_attribute("alt") if img else None
            img_alt = (raw_alt or "").strip()
            # Use img alt when it looks like a product title (e.g. "Classic Logo Hooded Sweatshirt - Navy")
            display_string = (img_alt if (img_alt and " - " in img_alt) else title) or title

            full_url = href if href.startswith("http") else f"{SUPREME_BASE}{href}"
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            if not _matches_keywords(display_string, self._keywords):
                continue
            if not _matches_color(display_string, self._colors):
                continue
            log.info("Keyword match (case-insensitive): '%s' matched %s", display_string, self._keywords)
            products.append(Product(title=display_string, url=full_url, category=self._category))

        return products

    async def run(self) -> None:
        await self._wait_for_drop()

        browser = await self._pw.chromium.launch(headless=self._headless)
        context = await self._create_context(browser)
        page = await context.new_page()
        await apply_stealth(page)

        try:
            log.info(
                "Monitor started – polling %s/collections/%s for keywords %s (case-insensitive)",
                SUPREME_BASE,
                self._category,
                self._keywords,
            )
            while not self._event.is_set():
                try:
                    found = await self._scrape_page(page)
                    if found:
                        log.info("Found %d matching product(s): %s", len(found), [p.title for p in found])
                        self._found_products = found
                        self._event.set()
                        return
                except Exception as exc:
                    log.warning("Monitor scrape cycle failed, retrying…", exc_info=True)

                jitter = random.uniform(JITTER_MIN, JITTER_MAX)
                await asyncio.sleep(jitter)
        finally:
            await context.close()
            await browser.close()
