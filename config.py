from __future__ import annotations

import os
from datetime import datetime
from typing import List, Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.path.join(os.path.dirname(__file__), ".env"),
        env_file_encoding="utf-8",
    )

    # Captcha
    captcha_api_key: str = ""
    captcha_provider: str = "2captcha"  # "2captcha" or "anticaptcha"

    # Database encryption
    db_encryption_key: str = ""

    # Proxies
    proxy_file_path: str = "proxies.txt"

    # Drop schedule
    drop_time: datetime

    # Target product
    target_category: str = "sweatshirts"
    target_keywords: str = "box logo,zip up,hooded,sweatshirt"
    target_sizes: str = "Small,Medium,Large"
    target_colors: str = ""

    # Checkout profile
    profile_name: str = "default"

    # Bot behaviour
    max_sessions: int = 2
    headless: bool = True
    dry_run: bool = False

    @field_validator("drop_time", mode="before")
    @classmethod
    def _parse_drop_time(cls, v: object) -> object:
        if isinstance(v, str):
            return datetime.fromisoformat(v)
        return v

    @property
    def keywords(self) -> List[str]:
        return [k.strip().lower() for k in self.target_keywords.split(",") if k.strip()]

    @property
    def sizes(self) -> List[str]:
        return [s.strip() for s in self.target_sizes.split(",") if s.strip()]

    @property
    def colors(self) -> List[str]:
        return [c.strip() for c in self.target_colors.split(",") if c.strip()]

    @property
    def proxy_file(self) -> str:
        path = self.proxy_file_path
        if not os.path.isabs(path):
            path = os.path.join(os.path.dirname(__file__), path)
        return path


def load_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
