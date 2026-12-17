"""Local adapters only. No HTTP requests, credentials, file paths or uploads."""

from datetime import timedelta
from typing import Protocol

from .loyalty import percent
from .models import Payment, now


class DemoGateway(Protocol):
    def fee(self, amount: int, settings: dict) -> int: ...
    def result(self, bill: Payment, scenario: str) -> str: ...


class RocketSimulator:
    def fee(self, amount: int, settings: dict) -> int:
        if not settings["rocket"] or not settings["low"] <= amount <= settings["high"]:
            raise ValueError
        return percent(amount, settings["fee"])

    def result(self, bill: Payment, scenario: str) -> str:
        if now() - bill.date >= timedelta(minutes=15):
            return "expired"
        if scenario not in ("waiting", "paid", "expired", "cancel", "error"):
            raise ValueError
        return scenario


gateway: DemoGateway = RocketSimulator()
