from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


@dataclass
class Profile:
    name: str
    first_name: str
    last_name: str
    email: str
    phone: str
    address1: str
    address2: str
    city: str
    state: str
    zip_code: str
    country: str
    card_number: str
    card_exp: str
    card_cvv: str
    id: Optional[int] = None


@dataclass
class Product:
    title: str
    url: str
    category: str = ""


class SessionStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    OUT_OF_STOCK = "out_of_stock"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class TaskResult:
    size: str
    status: SessionStatus
    color: str = ""
    product: Optional[Product] = None
    message: str = ""
    order_number: str = ""
