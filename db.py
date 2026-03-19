from __future__ import annotations

import os
import sqlite3
from typing import List, Optional

from cryptography.fernet import Fernet

from models import Profile

DB_PATH = os.path.join(os.path.dirname(__file__), "profiles.db")

_ENCRYPTED_FIELDS = {"email", "card_number", "card_exp", "card_cvv"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT UNIQUE NOT NULL,
    first_name  TEXT NOT NULL,
    last_name   TEXT NOT NULL,
    email       TEXT NOT NULL,
    phone       TEXT NOT NULL,
    address1    TEXT NOT NULL,
    address2    TEXT,
    city        TEXT NOT NULL,
    state       TEXT NOT NULL,
    zip         TEXT NOT NULL,
    country     TEXT NOT NULL DEFAULT 'US',
    card_number TEXT NOT NULL,
    card_exp    TEXT NOT NULL,
    card_cvv    TEXT NOT NULL
);
"""


class ProfileDB:
    def __init__(self, encryption_key: str, db_path: str = DB_PATH) -> None:
        self._fernet = Fernet(encryption_key.encode() if isinstance(encryption_key, str) else encryption_key)
        self._db_path = db_path
        self._conn = sqlite3.connect(self._db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.executescript(_SCHEMA)

    def _encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def _decrypt(self, token: str) -> str:
        return self._fernet.decrypt(token.encode()).decode()

    def _row_to_profile(self, row: sqlite3.Row) -> Profile:
        data = dict(row)
        for field in _ENCRYPTED_FIELDS:
            data[field] = self._decrypt(data[field])
        return Profile(
            id=data["id"],
            name=data["name"],
            first_name=data["first_name"],
            last_name=data["last_name"],
            email=data["email"],
            phone=data["phone"],
            address1=data["address1"],
            address2=data.get("address2") or "",
            city=data["city"],
            state=data["state"],
            zip_code=data["zip"],
            country=data["country"],
            card_number=data["card_number"],
            card_exp=data["card_exp"],
            card_cvv=data["card_cvv"],
        )

    def add_profile(self, profile: Profile) -> None:
        encrypted = {}
        for field in _ENCRYPTED_FIELDS:
            encrypted[field] = self._encrypt(getattr(profile, field))

        self._conn.execute(
            """
            INSERT INTO profiles (name, first_name, last_name, email, phone,
                                  address1, address2, city, state, zip, country,
                                  card_number, card_exp, card_cvv)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile.name,
                profile.first_name,
                profile.last_name,
                encrypted["email"],
                profile.phone,
                profile.address1,
                profile.address2,
                profile.city,
                profile.state,
                profile.zip_code,
                profile.country,
                encrypted["card_number"],
                encrypted["card_exp"],
                encrypted["card_cvv"],
            ),
        )
        self._conn.commit()

    def get_profile(self, name: str) -> Optional[Profile]:
        cur = self._conn.execute("SELECT * FROM profiles WHERE name = ?", (name,))
        row = cur.fetchone()
        if row is None:
            return None
        return self._row_to_profile(row)

    def list_profiles(self) -> List[Profile]:
        cur = self._conn.execute("SELECT * FROM profiles ORDER BY name")
        return [self._row_to_profile(row) for row in cur.fetchall()]

    def delete_profile(self, name: str) -> bool:
        cur = self._conn.execute("DELETE FROM profiles WHERE name = ?", (name,))
        self._conn.commit()
        return cur.rowcount > 0

    def close(self) -> None:
        self._conn.close()
