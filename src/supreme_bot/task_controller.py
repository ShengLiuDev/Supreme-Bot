from __future__ import annotations

import asyncio
import logging
from typing import List

from playwright.async_api import async_playwright

from captcha_solver import CaptchaSolver
from config import Settings
from db import ProfileDB
from models import Profile, SessionStatus, TaskResult
from monitor import ProductMonitor
from proxy_manager import ProxyManager
from session import CheckoutSession

log = logging.getLogger(__name__)


class TaskController:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._results: List[TaskResult] = []

    def _load_profile(self) -> Profile:
        db = ProfileDB(self._settings.db_encryption_key)
        try:
            profile = db.get_profile(self._settings.profile_name)
            if profile is None:
                raise SystemExit(
                    f"Profile '{self._settings.profile_name}' not found. "
                    "Run 'python main.py add-profile' first."
                )
            return profile
        finally:
            db.close()

    async def run(self) -> List[TaskResult]:
        profile = self._load_profile()
        proxy_mgr = ProxyManager(self._settings.proxy_file)
        captcha = CaptchaSolver(self._settings.captcha_api_key, self._settings.captcha_provider)
        sizes = self._settings.sizes
        colors = self._settings.colors or [""]
        dry_run = self._settings.dry_run

        if not sizes:
            raise SystemExit("TARGET_SIZES is empty – specify at least one size in .env")

        # Build (size, color) matrix, capped by MAX_SESSIONS
        session_combos = [(s, c) for s in sizes for c in colors]
        max_sess = self._settings.max_sessions
        if len(session_combos) > max_sess:
            log.warning(
                "Capping sessions from %d to MAX_SESSIONS=%d",
                len(session_combos), max_sess,
            )
            session_combos = session_combos[:max_sess]

        async with async_playwright() as pw:
            # Phase 1 – Monitor for the product drop
            log.info("=== Phase 1: Monitoring for product drop ===")
            monitor = ProductMonitor(
                playwright=pw,
                category=self._settings.target_category,
                keywords=self._settings.keywords,
                drop_time=self._settings.drop_time,
                proxy=proxy_mgr.get_next(),
                headless=self._settings.headless,
                dry_run=dry_run,
                colors=self._settings.colors,
            )

            monitor_task = asyncio.create_task(monitor.run())

            try:
                await asyncio.wait_for(monitor.event.wait(), timeout=1800)
            except asyncio.TimeoutError:
                monitor_task.cancel()
                raise SystemExit("Monitor timed out after 30 min without finding the product")

            await monitor_task
            products = monitor.products
            if not products:
                raise SystemExit("Monitor finished but returned no products")

            target_product = products[0]
            log.info(
                "=== Phase 2: Launching %d checkout session(s) for '%s' ===",
                len(session_combos), target_product.title,
            )

            # Phase 2 – Spawn one session per (size, color) combo
            tasks: list[asyncio.Task[TaskResult]] = []
            for size, color in session_combos:
                label = f"{color}/{size}" if color else size
                sess = CheckoutSession(
                    playwright=pw,
                    product=target_product,
                    size=size,
                    profile=profile,
                    captcha_solver=captcha,
                    color=color,
                    proxy=proxy_mgr.get_next(),
                    headless=self._settings.headless,
                    dry_run=dry_run,
                )
                tasks.append(asyncio.create_task(sess.run(), name=f"session-{label}"))

            done, pending = await asyncio.wait(tasks, return_when=asyncio.ALL_COMPLETED)

            for t in done:
                result = t.result()
                self._results.append(result)

            for t in pending:
                t.cancel()

        self._print_summary()
        return self._results

    def _print_summary(self) -> None:
        log.info("=" * 60)
        log.info("SESSION RESULTS")
        log.info("=" * 60)
        for r in self._results:
            icon = {
                SessionStatus.SUCCESS: "[OK]",
                SessionStatus.OUT_OF_STOCK: "[OOS]",
                SessionStatus.FAILED: "[FAIL]",
                SessionStatus.CANCELLED: "[CANCEL]",
            }.get(r.status, "[?]")
            color_str = f" Color %-10s" % r.color if r.color else ""
            log.info("  %s Size %-8s%s %s", icon, r.size, color_str, r.message or r.status.value)
        log.info("=" * 60)
