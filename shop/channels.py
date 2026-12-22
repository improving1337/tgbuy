from . import cryptobot, ton
from .config import settings

METHODS = ("xrocket", "sbp", "card", "ton", "cryptobot")


def fee(c, method):
    return c["fee"] if method == "xrocket" else c["bank_fees"][method]


def configured(c, method):
    return c["rocket"] if method == "xrocket" else method not in c["disabled_bank"]


def connected(method):
    if method == "cryptobot":
        return cryptobot.enabled()
    if method == "ton":
        return ton.enabled()
    if method == "xrocket":
        return bool(settings.xrocket_token)
    return bool(settings.banka_api_key and not settings.xrocket_testnet)


def enabled(c, method):
    return method in METHODS and configured(c, method) and connected(method)


def available_methods(c):
    return [m for m in c["payment_order"] if enabled(c, m)]


def balances(c, u):
    result = {}
    for m in available_methods(c):
        if m == "xrocket":
            result[m] = u.ref - u.bank_ref - u.ton_ref
        elif m == "ton":
            result[m] = u.ton_ref
        elif m == "card":
            result["card"] = u.bank_ref
    return result


def limit(c, method):
    if method == "cryptobot":
        return c["high"]
    return min(c["high"], 1000000 * 10000 // (10000 + fee(c, method)))
