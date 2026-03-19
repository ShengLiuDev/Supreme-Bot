from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import time
from typing import Dict, Optional

from playwright.async_api import Browser, BrowserContext, Page, Playwright

# #region agent log
_DBG_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "debug-65f7b7.log")
def _dbg(loc, msg, data=None, hyp=""):
    with open(_DBG_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"sessionId":"65f7b7","hypothesisId":hyp,"location":loc,"message":msg,"data":data or {},"timestamp":int(time.time()*1000)}) + "\n")
# #endregion

from captcha_solver import CaptchaSolver
from models import Product, Profile, SessionStatus, TaskResult
from stealth import apply_stealth

log = logging.getLogger(__name__)

# Minimal delay until captcha (human delay is in captcha_solver). Speeds add-to-cart → checkout.
ACTION_DELAY = (0.05, 0.2)
CF_WAIT_TIMEOUT = 30
CF_POLL_INTERVAL = 1.5
MAX_CHECKOUT_RETRIES = 10
RESTOCK_POLL_TIMEOUT = 600
RESTOCK_POLL_INTERVAL = (3.0, 5.0)

# ── Supreme DOM selectors (resilient, ordered by specificity) ────────────────
# These target the current Shopify-backed Supreme storefront.  Adjust if the
# DOM changes between seasons.

SEL_SIZE_OPTIONS = 'select[data-property-name="Size"], select[name="Size"], [data-option-name="Size"] select'
SEL_ADD_TO_CART = 'button[name="add"], button:has-text("Add to cart"), input[value="add to cart"]'
SEL_CHECKOUT_LINK = 'span:has-text("checkout"), a:has(span:has-text("checkout")), button:has(span:has-text("checkout")), a[href*="/checkout"], a[href*="/cart"], button:has-text("Checkout")'

# Checkout form fields
SEL_EMAIL = 'input[name="email"], input[autocomplete="email"], #email'
SEL_FIRST_NAME = 'input[name="firstName"], input[autocomplete="given-name"], input[name="first_name"]'
SEL_LAST_NAME = 'input[name="lastName"], input[autocomplete="family-name"], input[name="last_name"]'
SEL_ADDRESS1 = 'input[name="address1"], input[autocomplete="address-line1"]'
SEL_ADDRESS2 = 'input[name="address2"], input[autocomplete="address-line2"]'
SEL_CITY = 'input[name="city"], input[autocomplete="address-level2"]'
SEL_STATE = 'select[name="zone"], select[autocomplete="address-level1"], select[name="province"]'
SEL_ZIP = 'input[name="postalCode"], input[autocomplete="postal-code"], input[name="zip"]'
SEL_PHONE = 'input[name="phone"], input[autocomplete="tel"]'

# Payment fields (often inside iframes)
SEL_CARD_NUMBER = 'input[name="number"], input[autocomplete="cc-number"], input[placeholder*="Card number"]'
SEL_CARD_EXP = 'input[name="expiry"], input[autocomplete="cc-exp"], input[placeholder*="Expiration"]'
SEL_CARD_CVV = 'input[name="verification_value"], input[autocomplete="cc-csc"], input[placeholder*="Security code"]'

SEL_SUBMIT_ORDER = 'button[type="submit"]:has-text("Pay"), button:has-text("Complete order"), button:has-text("Process")'

SEL_ORDER_CONFIRM = '[data-step="thank_you"], :text("order confirmed"), :text("thank you"), :text("confirmation")'
SEL_OOS_INDICATOR = ':text("sold out"), :text("out of stock"), :text("unavailable")'

# Color swatches (Supreme uses clickable elements for color variants)
SEL_COLOR_SWATCHES = (
    'a[data-option-name="Color"], '
    'button[data-option-name="Color"], '
    'li[data-value], '
    'a[data-style-name], '
    'button[aria-label*="color" i], '
    'a[class*="swatch"], '
    'button[class*="swatch"]'
)


async def _jitter() -> None:
    await asyncio.sleep(random.uniform(*ACTION_DELAY))


async def _safe_fill(page: Page, selector: str, value: str) -> bool:
    """Try multiple comma-separated selectors; fill the first one found."""
    for sel in selector.split(", "):
        try:
            el = await page.wait_for_selector(sel, timeout=3000, state="visible")
            if el:
                await el.click()
                await _jitter()
                await el.fill(value)
                return True
        except Exception:
            continue
    return False


async def _wait_for_cloudflare(page: Page, label: str = "") -> bool:
    """If page title is 'Just a moment...' (Cloudflare challenge), wait up to CF_WAIT_TIMEOUT for it to pass."""
    title = await page.title()
    if "just a moment" not in title.lower():
        return True
    log.warning("[%s] Cloudflare challenge detected – waiting up to %ds", label, CF_WAIT_TIMEOUT)
    deadline = asyncio.get_event_loop().time() + CF_WAIT_TIMEOUT
    while asyncio.get_event_loop().time() < deadline:
        await asyncio.sleep(CF_POLL_INTERVAL)
        title = await page.title()
        if "just a moment" not in title.lower():
            log.info("[%s] Cloudflare challenge passed", label)
            return True
    log.error("[%s] Cloudflare challenge did not clear within %ds", label, CF_WAIT_TIMEOUT)
    return False


async def _safe_click(page: Page, selector: str, timeout: int = 5000) -> bool:
    for sel in selector.split(", "):
        try:
            el = await page.wait_for_selector(sel, timeout=timeout, state="visible")
            if el:
                await _jitter()
                await el.click()
                return True
        except Exception:
            continue
    return False


def _frame_by_url_contains(page: Page, *substrings: str):
    """Return the first frame whose URL contains any of the given substrings."""
    for frame in page.frames:
        u = frame.url or ""
        if any(s in u for s in substrings):
            return frame
    return None


async def _fill_card_in_iframe(page: Page, profile: Profile) -> None:
    """Card fields on Shopify checkouts live in separate PCI iframes (number, expiry, verification_value)."""
    # #region agent log
    frame_urls = [f.url for f in page.frames]
    _dbg("session.py:_fill_card_in_iframe:start", "all frames on page", {"frame_count": len(frame_urls), "frame_urls": frame_urls}, hyp="H2")
    # #endregion
    # Shopify PCI: one iframe per field (number-ltr, expiry-ltr, verification_value-ltr)
    frame_num = _frame_by_url_contains(page, "number-ltr", "card-fields", "shopifypaymentsapp")
    frame_exp = _frame_by_url_contains(page, "expiry-ltr", "card-fields", "shopifypaymentsapp")
    frame_cvv = _frame_by_url_contains(page, "verification_value-ltr", "card-fields", "shopifypaymentsapp")
    if frame_num or frame_exp or frame_cvv:
        # #region agent log
        _dbg("session.py:_fill_card_in_iframe:matched_frame", "found PCI iframes", {"num": frame_num is not None, "exp": frame_exp is not None, "cvv": frame_cvv is not None}, hyp="H2")
        # #endregion
        if frame_num:
            await _safe_fill_frame(frame_num, SEL_CARD_NUMBER, profile.card_number)
            await _jitter()
        if frame_exp:
            await _safe_fill_frame(frame_exp, SEL_CARD_EXP, profile.card_exp)
            await _jitter()
        if frame_cvv:
            await _safe_fill_frame(frame_cvv, SEL_CARD_CVV, profile.card_cvv)
        return

    # Fallback: single combined iframe (legacy) or main page
    for frame in page.frames:
        if "card-fields" in (frame.url or "") or "shopifypaymentsapp" in (frame.url or ""):
            await _safe_fill_frame(frame, SEL_CARD_NUMBER, profile.card_number)
            await _jitter()
            await _safe_fill_frame(frame, SEL_CARD_EXP, profile.card_exp)
            await _jitter()
            await _safe_fill_frame(frame, SEL_CARD_CVV, profile.card_cvv)
            return
    await _safe_fill(page, SEL_CARD_NUMBER, profile.card_number)
    await _jitter()
    await _safe_fill(page, SEL_CARD_EXP, profile.card_exp)
    await _jitter()
    await _safe_fill(page, SEL_CARD_CVV, profile.card_cvv)


async def _safe_fill_frame(frame, selector: str, value: str) -> bool:
    for sel in selector.split(", "):
        try:
            el = await frame.wait_for_selector(sel, timeout=3000, state="visible")
            if el:
                await el.click()
                await _jitter()
                await el.fill(value)
                return True
        except Exception:
            continue
    return False


class CheckoutSession:
    def __init__(
        self,
        playwright: Playwright,
        product: Product,
        size: str,
        profile: Profile,
        captcha_solver: CaptchaSolver,
        color: str = "",
        proxy: Optional[Dict[str, str]] = None,
        headless: bool = True,
        dry_run: bool = False,
    ) -> None:
        self._pw = playwright
        self._product = product
        self._size = size
        self._color = color
        self._profile = profile
        self._solver = captcha_solver
        self._proxy = proxy
        self._headless = headless
        self._dry_run = dry_run
        self._label = f"{self._color}/{self._size}" if self._color else self._size

    async def _create_context(self, browser: Browser) -> BrowserContext:
        device = self._pw.devices["iPhone 14 Pro Max"]
        ctx_kwargs: dict = {**device}
        if self._proxy:
            ctx_kwargs["proxy"] = self._proxy
        return await browser.new_context(**ctx_kwargs)

    async def _select_color(self, page: Page) -> bool:
        if not self._color:
            return True
        # Product from monitor may already be the right variant (title/alt contains color); skip swatch
        if self._product.title and self._color.lower() in self._product.title.lower():
            log.info("[%s] Product already matches color (from monitor), skipping swatch", self._label)
            return True
        try:
            for sel in SEL_COLOR_SWATCHES.split(", "):
                elements = await page.query_selector_all(sel)
                for el in elements:
                    text = (await el.inner_text()).strip()
                    aria = await el.get_attribute("aria-label") or ""
                    data_val = await el.get_attribute("data-value") or ""
                    style_name = await el.get_attribute("data-style-name") or ""
                    # Supreme often puts color in img alt (e.g. "Classic Logo Hooded Sweatshirt - Navy")
                    img = await el.query_selector("img")
                    img_alt = (await img.get_attribute("alt")) if img else ""
                    candidates = [text, aria, data_val, style_name, img_alt]
                    if any(self._color.lower() in (c or "").lower() for c in candidates):
                        await _jitter()
                        await el.click()
                        log.info("[%s] Selected color: %s", self._label, self._color)
                        return True
        except Exception:
            log.debug("[%s] Color selector error", self._label, exc_info=True)
        # Only warn if product title doesn't already match (we might be on correct variant from monitor)
        if not self._product.title or self._color.lower() not in self._product.title.lower():
            log.warning("[%s] Color '%s' not found – proceeding with default", self._label, self._color)
        return True

    async def _wait_for_restock(self, page: Page) -> bool:
        log.info("[%s] Item is OOS – polling for restock (timeout %ds)", self._label, RESTOCK_POLL_TIMEOUT)
        deadline = asyncio.get_event_loop().time() + RESTOCK_POLL_TIMEOUT
        while asyncio.get_event_loop().time() < deadline:
            await asyncio.sleep(random.uniform(*RESTOCK_POLL_INTERVAL))
            try:
                await page.reload(wait_until="domcontentloaded", timeout=30000)
            except Exception:
                log.debug("[%s] Restock poll reload failed", self._label, exc_info=True)
                continue
            if not await self._check_oos(page):
                log.info("[%s] Item is back in stock!", self._label)
                return True
        log.warning("[%s] Restock timeout reached", self._label)
        return False

    async def _select_size(self, page: Page) -> bool:
        try:
            select_el = await page.wait_for_selector(SEL_SIZE_OPTIONS, timeout=5000)
            if select_el is None:
                return False

            options = await select_el.evaluate(
                """el => Array.from(el.options).map(o => ({value: o.value, text: o.textContent.trim()}))"""
            )
            for opt in options:
                if self._size.lower() in opt["text"].lower():
                    await select_el.select_option(value=opt["value"])
                    log.info("[%s] Selected size: %s", self._size, opt["text"])
                    return True

            log.warning("[%s] Size not found in dropdown options: %s", self._size, [o["text"] for o in options])
            return False
        except Exception:
            log.debug("[%s] No size selector found – single-size item assumed", self._size)
            return True

    async def _check_oos(self, page: Page) -> bool:
        try:
            oos = await page.query_selector(SEL_OOS_INDICATOR)
            return oos is not None
        except Exception:
            return False

    async def _add_to_cart(self, page: Page) -> bool:
        return await _safe_click(page, SEL_ADD_TO_CART)

    async def _go_to_checkout(self, page: Page) -> bool:
        # Direct navigation is faster than hunting for a checkout link (~instant vs ~3s selector chain)
        checkout_url = f"{self._product.url.split('/products/')[0]}/checkout"
        await page.goto(checkout_url, wait_until="domcontentloaded", timeout=15000)
        # #region agent log
        _dbg("session.py:_go_to_checkout", "checkout page loaded", {"url": page.url}, hyp="H4")
        # #endregion
        if not await _wait_for_cloudflare(page, self._label):
            return False
        return True

    async def _fill_checkout(self, page: Page) -> None:
        p = self._profile

        # #region agent log
        _dbg("session.py:_fill_checkout:start", "checkout page state", {
            "url": page.url,
            "title": await page.title(),
        }, hyp="H4")
        # #endregion

        await _safe_fill(page, SEL_EMAIL, p.email)
        await _jitter()
        await _safe_fill(page, SEL_FIRST_NAME, p.first_name)
        await _jitter()
        await _safe_fill(page, SEL_LAST_NAME, p.last_name)
        await _jitter()

        # Address: type address1 then use first Shopify autocomplete suggestion (by ID) if present
        await _safe_fill(page, SEL_ADDRESS1, p.address1)
        await _jitter()
        await asyncio.sleep(random.uniform(0.35, 0.6))
        used_autocomplete = False
        try:
            suggestion = await page.wait_for_selector(
                "#shipping-address1-option-0, #shipping-address1-options li[role='option']",
                state="visible",
                timeout=2000,
            )
            if suggestion:
                await _jitter()
                await suggestion.click()
                await _jitter()
                used_autocomplete = True
                await asyncio.sleep(random.uniform(0.25, 0.5))
        except Exception:
            pass
        if not used_autocomplete:
            if p.address2:
                await _safe_fill(page, SEL_ADDRESS2, p.address2)
                await _jitter()
            await _safe_fill(page, SEL_CITY, p.city)
            await _jitter()
            for sel in SEL_STATE.split(", "):
                try:
                    el = await page.wait_for_selector(sel, timeout=2000, state="visible")
                    if el:
                        await el.select_option(label=p.state)
                        break
                except Exception:
                    continue
            await _jitter()
            await _safe_fill(page, SEL_ZIP, p.zip_code)
            await _jitter()

        await _safe_fill(page, SEL_PHONE, p.phone)
        await _jitter()

        # #region agent log
        _dbg("session.py:_fill_checkout:shipping_done", "shipping filled", {"used_autocomplete": used_autocomplete}, hyp="H1")
        # #endregion

        # #region agent log – check for "save" checkbox and "continue" button (H1, H4)
        try:
            save_cb = await page.query_selector('input[type="checkbox"][name*="save"], input[type="checkbox"][id*="save"], label:has-text("Save"), label:has-text("save")')
            continue_btn = await page.query_selector('button:has-text("Continue"), button:has-text("continue"), a:has-text("Continue to payment"), button[type="submit"]:has-text("Continue")')
            _dbg("session.py:_fill_checkout:ui_elements", "save checkbox / continue button", {
                "save_checkbox_found": save_cb is not None,
                "continue_button_found": continue_btn is not None,
            }, hyp="H1,H4")
        except Exception as e:
            _dbg("session.py:_fill_checkout:ui_elements_err", str(e), {}, hyp="H1,H4")
        # #endregion

        # Wait for payment section (PCI iframes) to be present before filling to avoid bouncing
        deadline = asyncio.get_event_loop().time() + 5.0
        while asyncio.get_event_loop().time() < deadline:
            if _frame_by_url_contains(page, "number-ltr"):
                break
            await asyncio.sleep(0.2)
        await _fill_card_in_iframe(page, p)

    async def _submit_order(self, page: Page) -> bool:
        return await _safe_click(page, SEL_SUBMIT_ORDER, timeout=10000)

    async def _check_confirmation(self, page: Page) -> bool:
        try:
            await page.wait_for_selector(SEL_ORDER_CONFIRM, timeout=30000)
            return True
        except Exception:
            return False

    def _result(self, status: SessionStatus, message: str = "") -> TaskResult:
        return TaskResult(
            size=self._size,
            status=status,
            color=self._color,
            product=self._product,
            message=message,
        )

    async def run(self) -> TaskResult:
        browser = await self._pw.chromium.launch(headless=self._headless)
        context = await self._create_context(browser)
        page = await context.new_page()
        await apply_stealth(page)

        try:
            return await self._execute(page)
        except asyncio.CancelledError:
            log.info("[%s] Session cancelled", self._label)
            return self._result(SessionStatus.CANCELLED)
        except Exception as exc:
            log.error("[%s] Session error: %s", self._label, exc, exc_info=True)
            return self._result(SessionStatus.FAILED, str(exc))
        finally:
            await context.close()
            await browser.close()

    async def _execute(self, page: Page) -> TaskResult:
        # Stagger sessions so they don't all hit the site at once (reduces Cloudflare triggers)
        await asyncio.sleep(random.uniform(0.5, 2.0))
        log.info("[%s] Opening product page: %s", self._label, self._product.url)
        await page.goto(self._product.url, wait_until="domcontentloaded", timeout=30000)
        if not await _wait_for_cloudflare(page, self._label):
            return self._result(SessionStatus.FAILED, "Cloudflare challenge not cleared on product page")
        # Wait for JS to render the product page (add-to-cart button, swatches, etc.)
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            pass

        # Handle initial OOS with restock polling
        if await self._check_oos(page):
            if not await self._wait_for_restock(page):
                return self._result(SessionStatus.OUT_OF_STOCK)

        await self._select_color(page)

        # No size selection on Supreme product page (no visible size text); add to cart immediately
        log.info("[%s] Adding to cart", self._label)
        if not await self._add_to_cart(page):
            return self._result(SessionStatus.FAILED, "Failed to click Add to Cart")
        # Wait for cart badge to confirm the item was actually added before navigating
        try:
            await page.wait_for_selector(
                'span[data-testid="mini-cart-count"]',
                state="visible",
                timeout=5000,
            )
            log.info("[%s] Cart updated – item confirmed in cart", self._label)
        except Exception:
            log.warning("[%s] Cart badge not detected – proceeding anyway", self._label)

        log.info("[%s] Navigating to checkout", self._label)
        if not await self._go_to_checkout(page):
            return self._result(SessionStatus.FAILED, "Cloudflare challenge not cleared at checkout")
        await _jitter()

        for attempt in range(1, MAX_CHECKOUT_RETRIES + 1):
            log.info("[%s] Filling checkout form (attempt %d/%d)", self._label, attempt, MAX_CHECKOUT_RETRIES)
            await self._fill_checkout(page)
            await _jitter()

            try:
                await self._solver.solve_if_present(page)
            except Exception as e:
                log.warning("[%s] Captcha solve failed: %s – waiting 90s for manual completion", self._label, e)
                await asyncio.sleep(90)
            await _jitter()

            if self._dry_run:
                # #region agent log
                _dbg("session.py:_execute:dry_run_exit", "dry run checkpoint", {"url": page.url, "attempt": attempt}, hyp="H4")
                # #endregion
                log.info("[%s] DRY RUN: would submit order here – skipping", self._label)
                return self._result(SessionStatus.SUCCESS, "(dry run)")

            log.info("[%s] Submitting order", self._label)
            await self._submit_order(page)

            if await self._check_confirmation(page):
                log.info("[%s] Order confirmed!", self._label)
                return self._result(SessionStatus.SUCCESS)

            # Mid-checkout OOS: wait for restock instead of giving up
            if await self._check_oos(page):
                if await self._wait_for_restock(page):
                    log.info("[%s] Restocked mid-checkout – restarting from product page", self._label)
                    return await self._execute(page)
                return self._result(SessionStatus.OUT_OF_STOCK)

            log.warning("[%s] Confirmation not detected, retrying…", self._label)
            await asyncio.sleep(random.uniform(2, 4))

        return self._result(SessionStatus.FAILED, "Checkout retries exhausted without confirmation")
