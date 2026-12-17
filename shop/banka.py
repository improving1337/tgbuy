"""Banka Bot RUB payments. The merchant includes its fee in the requested amount."""

import asyncio
import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID

import aiohttp

from .config import settings
from .models import now
from .xrocket import GatewayError, RemoteInvoice

FEE = 8
MAX_CREDIT = 1000000 * 100 // (100 + FEE)
METHODS = ("sbp", "card")
BASE = "https://api.banka.bot/v1/payments"


@dataclass(frozen=True)
class BankResult(RemoteInvoice):
    total: int | None = None
    error: str | None = None


def rejection(status, body):
    # Never persist raw gateway responses, credentials or payer details.
    code = {401: "unauthorized", 403: "payments_closed"}.get(status, "invalid_request")
    try:
        data = json.loads(body)
        error = data.get("error", data)
        value = error.get("code") if isinstance(error, dict) else error
        if value in (
            "amount_not_supported",
            "method_unavailable",
            "payments_closed",
            "unauthorized",
            "invalid_request",
        ):
            code = value
    except (ValueError, AttributeError):
        pass
    return BankResult(None, "cancelled", None, error=code)


def enabled():
    return bool(settings.banka_api_key and not settings.xrocket_testnet)


def requested_kopecks(bill):
    # Old orders used the net amount; retries must preserve their original payload.
    return bill.rubles * 100 + (bill.fee_kopecks or 0)


async def request(bill):
    headers = {"Authorization": f"Bearer {settings.banka_api_key.get_secret_value()}"}
    url, verb, payload = BASE, "POST", None
    if bill.provider_id:
        url += "/" + str(UUID(bill.provider_id))
        verb = "GET"
    else:
        headers["Idempotency-Key"] = bill.reference
        payload = dict(
            amount=requested_kopecks(bill) / 100,
            currency="RUB",
            method=bill.method,
            order_id=bill.reference,
            description="Пополнение баланса",
        )
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=30)
    ) as session:
        async with session.request(
            verb, url, json=payload, headers=headers, allow_redirects=False
        ) as response:
            if verb == "POST" and response.status in (400, 401, 403):
                result = rejection(response.status, await response.text())
                logging.warning(
                    "Banka invoice #%s: HTTP %s, %s",
                    bill.id,
                    response.status,
                    result.error,
                )
                return result
            if response.status != (201 if verb == "POST" else 200):
                raise GatewayError
            return json.loads(await response.text(), parse_float=Decimal)


async def sync(bill, action):
    if not enabled() or bill.method not in METHODS or action not in ("check", "create"):
        raise GatewayError
    if not bill.provider_id and (now() - bill.date).total_seconds() > 900:
        raise GatewayError
    try:
        data = await request(bill)
        if isinstance(data, BankResult):
            return data
        pid = str(UUID(data["payment_id"]))
        status = {
            "pending": "active",
            "paid": "paid",
            "expired": "expired",
            "cancelled": "cancelled",
        }[data["status"]]
        if (
            bill.provider_id
            and pid != bill.provider_id
            or data["order_id"] != bill.reference
            or data["currency"] != "RUB"
            or data["method"] != bill.method
            or Decimal(str(data["amount"])) * 100 != requested_kopecks(bill)
        ):
            raise GatewayError
        link = None
        total = None
        if status in ("active", "paid"):
            # Some tariffs charge the merchant. Missing totals on a later
            # status response must not overwrite the original quote.
            raw = data.get("amount_total")
            value = (
                Decimal(str(raw)) * 100
                if raw is not None
                else (bill.cents if bill.provider_id else requested_kopecks(bill))
            )
            if not isinstance(value, int) and not value.is_finite():
                raise GatewayError
            if not requested_kopecks(bill) <= value <= 10**12 or value != int(value):
                raise GatewayError
            total = int(value)
            if (
                status == "active"
                and bill.fee_kopecks is not None
                and total != requested_kopecks(bill)
            ):
                logging.warning(
                    "Banka invoice #%s: additional payer fee. Set merchant as fee payer.",
                    bill.id,
                )
                return BankResult(pid, "cancelled", None, error="extra_fee")
        if status == "active":
            link = data.get("payment_url") or bill.link
            parsed = urlsplit(link)
            if parsed.scheme != "https" or parsed.netloc != "pay.banka.bot":
                raise GatewayError
        return BankResult(pid, status, link, total=total)
    except (
        aiohttp.ClientError,
        asyncio.TimeoutError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        ArithmeticError,
    ) as exc:
        raise GatewayError from exc
