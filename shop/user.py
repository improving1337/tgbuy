from .ui.account import account
from .ui.base import home
from .ui.buy import buy
from .ui.community import community
from .ui.deposits import deposits


def route(db, u, key, args, text, bot):
    if key.startswith("x") or key in ("deposit", "withdraw"):
        return deposits(db, u, key, args, text)
    if key == "home":
        return home(db)
    if (
        key
        in "catalog filter limit reset filters sort history detail download confirm cancelorder change card quantity".split()
    ):
        return buy(db, u, key, args, text)
    if (
        key
        in "info news page help tickets compose thread reply close reviews write rate review".split()
    ):
        return community(db, u, key, args, text)
    return account(db, u, key, args, text, bot)
