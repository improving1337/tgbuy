"""Crypto Pay fiat invoices. All local amounts are in kopecks."""

import re
from decimal import Decimal

import aiohttp

from .config import settings
from .xrocket import GatewayError, RemoteInvoice, amount

API = "https://pay.crypt.bot/api/"


def enabled():
    return bool(settings.cryptobot_token and not settings.xrocket_testnet)


async def request(method, **params):
    if not enabled():
        raise GatewayError
    headers = {"Crypto-Pay-API-Token": settings.cryptobot_token.get_secret_value()}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=9)) as client:
            async with client.post(
                API + method, json=params, headers=headers, allow_redirects=False
            ) as response:
                if response.status != 200:
                    raise GatewayError
                data = await response.json()
    except (TimeoutError, aiohttp.ClientError, ValueError):
        raise GatewayError from None
    if not isinstance(data, dict) or data.get("ok") is not True:
        raise GatewayError
    return data.get("result")


def verify(data, bill):
    if not isinstance(data, dict):
        raise GatewayError
    identifier = data.get("invoice_id")
    value = data.get("amount")
    status = data.get("status")
    if (
        type(identifier) is not int
        or identifier <= 0
        or (bill.provider_id and bill.provider_id != f"cryptobot:{identifier}")
        or data.get("payload") != bill.reference
        or data.get("currency_type") != "fiat"
        or data.get("fiat") != "RUB"
        or not isinstance(value, str)
        or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,18})?", value)
        or Decimal(value) != Decimal(amount(bill.cents))
        or status not in ("active", "paid", "expired")
    ):
        raise GatewayError
    link = None
    if status == "active":
        link = data.get("bot_invoice_url")
        if not isinstance(link, str) or not re.fullmatch(
            r"https://t\.me/(?i:CryptoBot)\?start=[a-zA-Z0-9_-]+", link
        ):
            raise GatewayError
    # Provider IDs share a unique constraint across all payment gateways.
    return RemoteInvoice(f"cryptobot:{identifier}", status, link)


async def sync(bill, action="check"):
    if bill.method != "cryptobot" or bill.testnet or not enabled():
        raise GatewayError
    if action == "create" and not bill.provider_id and bill.status == "creating":
        data = await request(
            "createInvoice", currency_type="fiat", fiat="RUB",
            amount=amount(bill.cents), payload=bill.reference, expires_in=900,
        )
        return verify(data, bill)
    if action != "check":
        raise GatewayError
    # After an ambiguous creation timeout, recover by payload without reissuing.
    params = {"count": 100}
    if bill.provider_id:
        params = {"invoice_ids": bill.provider_id.removeprefix("cryptobot:")}
    result = await request("getInvoices", **params)
    if not isinstance(result, dict) or not isinstance(result.get("items"), list):
        raise GatewayError
    matches = [
        item for item in result["items"]
        if isinstance(item, dict) and item.get("payload") == bill.reference
    ]
    if len(matches) != 1:
        raise GatewayError
    return verify(matches[0], bill)
