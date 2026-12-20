"""Native TON (GRAM) transfers. No signing keys or outgoing transfers."""

import asyncio
import base64
import binascii
import json
import re
import secrets
import time
from datetime import UTC, timedelta
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlsplit

import aiohttp

from .config import settings
from .models import RocketInvoice, now
from .xrocket import GatewayError, RemoteInvoice

NANO = 10**9
MIN_PAYMENT = NANO // 10
LIFETIME = timedelta(minutes=30)
_rate_lock = asyncio.Lock()
_scan_lock = asyncio.Lock()
_rate = None
_recent = None


def normalize(address):
    if re.fullmatch(r"(?:0|-1):[0-9a-fA-F]{64}", address):
        return address.upper()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{48}", address):
        raise ValueError
    raw = base64.urlsafe_b64decode(address)
    if (
        raw[0] not in (0x11, 0x51)
        or raw[1] not in (0, 255)
        or binascii.crc_hqx(raw[:-2], 0) != int.from_bytes(raw[-2:], "big")
    ):
        raise ValueError
    return f"{int.from_bytes(raw[1:2], signed=True)}:{raw[2:34].hex().upper()}"


def enabled():
    if settings.xrocket_testnet or not settings.wallet_address:
        return False
    try:
        normalize(settings.wallet_address)
        return True
    except ValueError:
        return False


def grams(nano):
    return f"{nano // NANO}.{nano % NANO:09d}".rstrip("0").rstrip(".") + " GRAM"


def convert(kopecks, rate):
    return int(
        (Decimal(kopecks) * NANO / 100 / Decimal(rate)).to_integral_value(
            rounding=ROUND_HALF_UP
        )
    )


def unique_amount(store, amount):
    used = {b.cents for b in store.all(RocketInvoice) if b.method == "ton"}
    # A unique fractional tail identifies a transfer without a comment.
    for _ in range(1000):
        value = amount + secrets.randbelow(9999) + 1
        if value not in used:
            return value
    raise ValueError


async def get(url, params, headers):
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=15)
    ) as session:
        async with session.get(
            url, params=params, headers=headers, allow_redirects=False
        ) as response:
            if response.status in (400, 404) and "tokens" in params:
                return {}
            if response.status != 200:
                raise GatewayError
            return await response.json(
                loads=lambda s: json.loads(s, parse_float=Decimal)
            )


async def rub_rate():
    global _rate
    async with _rate_lock:
        if _rate and time.monotonic() - _rate[0] < 60:
            return _rate[1]
        key = settings.tonapi_key
        headers = {"Authorization": "Bearer " + key.get_secret_value()} if key else {}
        try:
            for token in ("gram", "ton"):
                data = await get(
                    "https://tonapi.io/v2/rates",
                    dict(tokens=token, currencies="rub"),
                    headers,
                )
                for name, info in data.get("rates", {}).items():
                    if name.upper() not in ("GRAM", "TON"):
                        continue
                    prices = info.get("prices", {})
                    rate = Decimal(str(prices.get("RUB", prices.get("rub", 0))))
                    if rate.is_finite() and Decimal("0.001") <= rate <= 10**9:
                        _rate = (time.monotonic(), str(rate))
                        return str(rate)
        except (
            aiohttp.ClientError,
            TimeoutError,
            ArithmeticError,
            ValueError,
            TypeError,
            AttributeError,
        ) as exc:
            raise GatewayError from exc
        raise GatewayError


def incoming(tx, wallet):
    try:
        msg = tx["in_msg"]
        desc = tx["description"]
        if (
            tx["finality"] == "finalized"
            and tx["emulated"] is False
            and desc["aborted"] is False
            and desc["compute_ph"]["success"] is True
            and msg["bounced"] is False
            and normalize(tx["account"]) == wallet
            and normalize(msg["destination"]) == wallet
            and normalize(msg["source"]) != wallet
            and isinstance(tx["hash"], str)
            and isinstance(msg["value"], (str, int))
            and str(msg["value"]).isdecimal()
            and tx["hash"]
        ):
            return int(msg["value"]), int(tx["now"]), "ton:" + tx["hash"]
    except (ValueError, TypeError, KeyError):
        pass
    return None


async def transfers(address, start):
    global _recent
    async with _scan_lock:
        if (
            _recent
            and _recent[0] == address
            and time.monotonic() - _recent[1] < 10
            and _recent[2] == start // 1800 * 1800
        ):
            return _recent[3]
        key = settings.toncenter_api_key
        headers = {"X-API-Key": key.get_secret_value()} if key else {}
        # Share the same time range between invoices issued in the same half hour.
        window = start // 1800 * 1800
        result = []
        wallet = normalize(address)
        for offset in range(0, 500, 100):
            data = await get(
                "https://toncenter.com/api/v3/transactions",
                dict(
                    account=address,
                    limit=100,
                    offset=offset,
                    sort="desc",
                    start_utime=window,
                    end_utime=window + 3600,
                ),
                headers,
            )
            rows = data["transactions"]
            if not isinstance(rows, list):
                raise GatewayError
            result.extend(t for row in rows if (t := incoming(row, wallet)))
            if len(rows) < 100:
                _recent = (address, time.monotonic(), window, result)
                return result
            await asyncio.sleep(1.1)
        # Never expire an invoice on an incomplete scan.
        raise GatewayError


async def sync(bill, action):
    if (
        action != "check"
        or bill.testnet
        or settings.xrocket_testnet
        or bill.method != "ton"
    ):
        raise GatewayError
    try:
        address = urlsplit(bill.link).path.lstrip("/")
        normalize(address)
        start = int(bill.date.replace(tzinfo=UTC).timestamp())
        end = start + int(LIFETIME.total_seconds())
        for amount, stamp, txid in await transfers(address, start):
            if amount == bill.cents and start <= stamp <= end:
                return RemoteInvoice(txid, "paid", bill.link)
        expired = now() >= bill.date + LIFETIME
        return RemoteInvoice(None, "expired" if expired else "active", bill.link)
    except (
        aiohttp.ClientError,
        TimeoutError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
    ) as exc:
        raise GatewayError from exc
