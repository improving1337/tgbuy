from .ui.account import account
from .ui.buy import buy
from .ui.community import community
from .ui.deposits import deposits
from .ui.services import SERVICES, services


def route(db, u, key, args, text, bot):
    if key == "services" or key in SERVICES:
        return services(db, u, key)
    if key.startswith("x") or key in ("deposit", "withdraw"):
        return deposits(db, u, key, args, text)
    if (
        key
        in "catalog filter limit reset filters sort history detail download confirm cancelorder change card quantity".split()
    ):
        return buy(db, u, key, args, text)
    if key in "info news page help tickets compose thread reply close".split():
        return community(db, u, key, args, text)
    return account(db, u, key, args, text, bot)
