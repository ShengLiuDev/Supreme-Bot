"""Thin wrapper around playwright-stealth for async pages."""
from __future__ import annotations

import logging

from playwright.async_api import Page

log = logging.getLogger(__name__)

_STEALTH_AVAILABLE = False

try:
    from playwright_stealth import stealth_async  # type: ignore[import-untyped]
    _STEALTH_AVAILABLE = True
except ImportError:
    log.warning(
        "playwright-stealth is not installed – running without stealth patches. "
        "Install it with: pip install playwright-stealth"
    )


async def apply_stealth(page: Page) -> None:
    """Apply anti-fingerprinting patches to a Playwright page.

    Silently no-ops if playwright-stealth is not installed.
    """
    if _STEALTH_AVAILABLE:
        await stealth_async(page)
