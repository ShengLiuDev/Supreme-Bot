from __future__ import annotations

import asyncio
import logging
import random
from typing import Optional

from playwright.async_api import Page

log = logging.getLogger(__name__)

HCAPTCHA_IFRAME_SEL = 'iframe[src*="hcaptcha.com"]'
HCAPTCHA_SITEKEY_SEL = '[data-sitekey]'

HUMAN_SOLVE_DELAY = (1.0, 1.8)
POST_INJECT_DELAY = (0.5, 1.5)


async def _detect_hcaptcha(page: Page) -> Optional[str]:
    """Return the hCaptcha sitekey if a challenge is present, else None."""
    try:
        frame_el = await page.query_selector(HCAPTCHA_IFRAME_SEL)
        if frame_el:
            sitekey_el = await page.query_selector(HCAPTCHA_SITEKEY_SEL)
            if sitekey_el:
                return await sitekey_el.get_attribute("data-sitekey")

            src = await frame_el.get_attribute("src") or ""
            if "sitekey=" in src:
                return src.split("sitekey=")[1].split("&")[0]
    except Exception:
        log.debug("hCaptcha detection error", exc_info=True)
    return None


async def _solve_2captcha(api_key: str, sitekey: str, page_url: str) -> str:
    from twocaptcha import TwoCaptcha

    solver = TwoCaptcha(api_key)

    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        None,
        lambda: solver.hcaptcha(sitekey=sitekey, url=page_url),
    )
    return result["code"]


async def _solve_anticaptcha(api_key: str, sitekey: str, page_url: str) -> str:
    from anticaptchaofficial.hcaptchaproxyless import hCaptchaProxyless

    solver = hCaptchaProxyless()
    solver.set_verbose(0)
    solver.set_key(api_key)
    solver.set_website_url(page_url)
    solver.set_website_key(sitekey)

    loop = asyncio.get_running_loop()
    token = await loop.run_in_executor(None, solver.solve_and_return_solution)
    if not token:
        raise RuntimeError(f"Anti-Captcha failed: {solver.error_code}")
    return token


async def _inject_token(page: Page, token: str) -> None:
    await page.evaluate(
        """(token) => {
            const hResp = document.querySelector('[name="h-captcha-response"]');
            const gResp = document.querySelector('[name="g-recaptcha-response"]');
            if (hResp) hResp.value = token;
            if (gResp) gResp.value = token;
        }""",
        token,
    )


class CaptchaSolver:
    def __init__(self, api_key: str, provider: str = "2captcha") -> None:
        self._api_key = api_key
        self._provider = provider.lower()

    async def solve_if_present(self, page: Page) -> bool:
        """Detect, solve, and inject a captcha token. Returns True if solved."""
        sitekey = await _detect_hcaptcha(page)
        if sitekey is None:
            return False

        log.info("hCaptcha detected (sitekey=%s…), solving via %s", sitekey[:12], self._provider)
        page_url = page.url

        try:
            if self._provider == "2captcha":
                token = await _solve_2captcha(self._api_key, sitekey, page_url)
            elif self._provider in ("anticaptcha", "anti-captcha"):
                token = await _solve_anticaptcha(self._api_key, sitekey, page_url)
            else:
                raise ValueError(f"Unknown captcha provider: {self._provider}")
        except Exception:
            log.error("Primary captcha solver (%s) failed, attempting fallback", self._provider, exc_info=True)
            fallback = "anticaptcha" if self._provider == "2captcha" else "2captcha"
            if fallback == "2captcha":
                token = await _solve_2captcha(self._api_key, sitekey, page_url)
            else:
                token = await _solve_anticaptcha(self._api_key, sitekey, page_url)

        delay = random.uniform(*HUMAN_SOLVE_DELAY)
        log.info("Waiting %.1fs before injecting token (human-speed delay)", delay)
        await asyncio.sleep(delay)

        await _inject_token(page, token)
        log.info("Captcha token injected successfully")

        await asyncio.sleep(random.uniform(*POST_INJECT_DELAY))
        return True
