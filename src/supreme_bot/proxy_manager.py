from __future__ import annotations

import itertools
import logging
from pathlib import Path
from typing import Dict, List, Optional

log = logging.getLogger(__name__)


def _parse_proxy_line(line: str) -> Optional[Dict[str, str]]:
    """Parse a single proxy line.

    Supported formats:
        host:port
        host:port:user:pass
        http://user:pass@host:port
        https://user:pass@host:port
        socks5://user:pass@host:port   (e.g. Infatica rotating residential)
    """
    line = line.strip()
    if not line or line.startswith("#"):
        return None

    if line.startswith("http://") or line.startswith("https://") or line.startswith("socks5://"):
        return {"server": line}

    parts = line.split(":")
    if len(parts) == 2:
        host, port = parts
        return {"server": f"http://{host}:{port}"}
    if len(parts) == 4:
        host, port, user, password = parts
        return {
            "server": f"http://{host}:{port}",
            "username": user,
            "password": password,
        }

    log.warning("Skipping malformed proxy line: %s", line)
    return None


class ProxyManager:
    def __init__(self, proxy_file: str) -> None:
        self._proxies: List[Dict[str, str]] = []
        self._cycle: itertools.cycle[Dict[str, str]] | None = None
        self._load(proxy_file)

    def _load(self, proxy_file: str) -> None:
        path = Path(proxy_file)
        if not path.exists():
            log.info("No proxy file found at %s – running without proxies", path)
            return

        for raw_line in path.read_text(encoding="utf-8").splitlines():
            proxy = _parse_proxy_line(raw_line)
            if proxy:
                self._proxies.append(proxy)

        if self._proxies:
            self._cycle = itertools.cycle(self._proxies)
            log.info("Loaded %d proxies from %s", len(self._proxies), path)
        else:
            log.warning("Proxy file %s contained no valid entries", path)

    @property
    def available(self) -> bool:
        return bool(self._proxies)

    def get_next(self) -> Optional[Dict[str, str]]:
        if self._cycle is None:
            return None
        return next(self._cycle)
