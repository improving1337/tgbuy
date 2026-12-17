"""xRocket Pay API (Current). Only the provider can settle a payment."""

import re
import time
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlsplit

import aiohttp

from .config import settings

PRODUCTION = "https://pay.api.xrocket.exchange/api/v1"
TESTNET = "https://pay.api.testnet.xrocket.exchange/api/v1"
PENDING = ("creating", "active", "partially_paid")
FINAL = ("paid", "expired", "cancelled")


class GatewayError(Exception):
    """Never include request headers, payment links or upstream bodies in errors."""


def amount(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


@dataclass(frozen=True)
class RemoteInvoice:
    provider_id: str | None
    status: str
    link: str | None


def verify(data, bill):
    if not isinstance(data, dict):
        raise GatewayError
    price = data.get("priceAmount")
    uid = data.get("id")
    state = data.get("status")
    if (
        not isinstance(uid, str)
        or not uid
        or len(uid) > 100
        or (bill.provider_id and bill.provider_id != uid)
        or data.get("clientInvoiceId") != bill.reference
        or data.get("priceCurrency") != "USDT"
        or not isinstance(price, str)
        or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,18})?", price)
        or Decimal(price) != Decimal(amount(bill.cents))
        or state not in ("active", "partially_paid", *FINAL)
    ):
        raise GatewayError
    link = None
    if state == "active":
        links = data.get("links")
        if not isinstance(links, dict):
            raise GatewayError
        link = links.get("telegramBotLink")
        if not isinstance(link, str) or not link.startswith("https://t.me/"):
            raise GatewayError
        url = urlsplit(link)
        if (
            url.path.lower() not in ("/xrocket", "/xrocket_testnet_bot", "/ton_rocket")
            or not url.query
        ):
            raise GatewayError
    return RemoteInvoice(uid, state, link)


class RocketPay:
    def __init__(self):
        self.resume_at = 0.0

    async def request(self, method, path, **kwargs):
        if not settings.xrocket_token or time.monotonic() < self.resume_at:
            raise GatewayError
        base = TESTNET if settings.xrocket_testnet else PRODUCTION
        headers = {
            "Authorization": "Bearer " + settings.xrocket_token.get_secret_value(),
            "Accept": "application/json",
        }
        timeout = aiohttp.ClientTimeout(total=9)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as client:
                async with client.request(
                    method,
                    base + path,
                    headers=headers,
                    allow_redirects=False,
                    **kwargs,
                ) as response:
                    if response.status == 429:
                        wait = response.headers.get("Retry-After", "60")
                        self.resume_at = time.monotonic() + max(
                            1, int(wait) if wait.isdecimal() else 60
                        )
                    if response.status not in (200, 201, 204):
                        raise GatewayError
                    if method != "DELETE":
                        return await response.json()
        except (TimeoutError, aiohttp.ClientError, ValueError):
            raise GatewayError from None

    async def rub_rate(self):
        rows = await self.request(
            "GET", "/rates", params={"base": "RUB", "assets": "USDT"}
        )
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and row.get("currency") == "USDT":
                    price = row.get("rate")
                    if (
                        isinstance(price, str)
                        and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,18})?", price)
                        and Decimal(price) > 0
                    ):
                        return price
        raise GatewayError

    async def payout(self, p, submit=False):
        if (
            not p.reference
            or p.uid <= 0
            or p.testnet != settings.xrocket_testnet
            or p.status != "sending"
        ):
            raise GatewayError
        params = {"clientPayoutId": p.reference}
        if submit:
            result = await self.request(
                "POST",
                "/payouts",
                json={
                    **params,
                    "asset": "USDT",
                    "amount": amount(p.cents),
                    "target": str(p.uid),
                    "targetType": "telegram_user_id",
                },
            )
        else:
            result = await self.request("GET", "/payout", params=params)
        if not isinstance(result, dict):
            raise GatewayError
        target_type = result.get("targetType")
        # xRocket can return its own resolved user_id in place of a Telegram ID.
        remote = result.get("payoutId")
        value = result.get("amount")
        if (
            result.get("clientPayoutId") != p.reference
            or result.get("asset") != "USDT"
            or not isinstance(remote, str)
            or not remote
            or (p.provider_id and p.provider_id != remote)
            or not isinstance(value, str)
            or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,18})?", value)
            or Decimal(value) != Decimal(amount(p.cents))
            or result.get("status") not in ("pending", "finished", "failed")
            or target_type not in ("user_id", "telegram_user_id")
            or not str(result.get("target", "")).isdecimal()
            or (
                target_type == "telegram_user_id"
                and str(result["target"]) != str(p.uid)
            )
        ):
            raise GatewayError
        return remote, result["status"]

    async def sync(self, bill, action="check"):
        if bill.testnet != settings.xrocket_testnet:
            raise GatewayError
        params = {"clientInvoiceId": bill.reference}
        if action == "create":
            data = await self.request(
                "POST",
                "/invoices",
                json={
                    **params,
                    "priceCurrency": "USDT",
                    "payCurrencies": ["USDT"],
                    "priceAmount": amount(bill.cents),
                    "numPayments": 1,
                    "expiresIn": 900000,
                },
            )
        else:
            if action == "cancel":
                if bill.status != "active":
                    raise GatewayError
                await self.request("DELETE", "/invoice", params=params)
            data = await self.request("GET", "/invoice", params=params)
        return verify(data, bill)


api = RocketPay()
