import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from time import time

from .catalog import units
from .deposits import credit
from .finance import approve, converted, credit_ref, log, resolve
from .icons import ICONS
from .loyalty import percent, tier
from .models import (
    Audit,
    Config,
    Order,
    Payment,
    Product,
    Promo,
    Review,
    RocketInvoice,
    Ticket,
    Unit,
    User,
    now,
)
from .orders import refund
from .ui.base import number
from .ui.texts import DEFAULTS, DESCRIPTION, LICENSE, PAGES, TYPES


def rate(s):
    try:
        n = Decimal(s.strip().replace(",", ".")) * 100
        if not 0 <= n <= 10000 or n != int(n):
            raise ValueError
        return int(n)
    except InvalidOperation:
        raise ValueError from None


def setting(c, k, s):
    if k in ("rocket", "maintenance"):
        return not c[k]
    if k in ("low", "high", "wmin", "wmax"):
        n = number(s)
        updated = {**c, k: n}
        if updated["low"] > updated["high"] or updated["wmin"] > updated["wmax"]:
            raise ValueError
        return n
    if k == "fee":
        return rate(s)
    if k in ("refs", "tiers"):
        result = []
        pieces = s.split(";")
        if len(pieces) != len(DEFAULTS[k]):
            raise ValueError
        for (name, _, _), item in zip(DEFAULTS[k], pieces):
            low, r = item.split(":")
            low = number(low, 0, 10**9)
            r = rate(r)
            if (
                (not result and low)
                or result
                and (low <= result[-1][1] or r < result[-1][2])
            ):
                raise ValueError
            result.append([name, low, r])
        return result
    if k == "icons":
        values = dict(c[k])
        for line in s.splitlines():
            key, id = line.split("=")
            if key not in ICONS:
                raise ValueError
            if id == "-":
                values.pop(key, None)
            elif re.fullmatch("[1-9][0-9]{0,19}", id):
                values[key] = id
            else:
                raise ValueError
        return values
    if k == "news":
        if s == "-":
            return DEFAULTS["news"]
        if not re.fullmatch(r"https://t\.me/[a-zA-Z0-9_]{5,32}", s):
            raise ValueError
    if len(s) > (2500 if k in PAGES else 50 if k == "title" else 800):
        raise ValueError
    return s


def promo_values(text):
    name, kind, value, end, total, per, minimum = map(str.strip, text.split("|"))
    if not re.fullmatch("[A-Za-z0-9_-]{2,32}", name) or kind not in TYPES:
        raise ValueError
    expires = datetime.strptime(end, "%d.%m.%Y") + timedelta(days=1)
    if expires <= now():
        raise ValueError
    return dict(
        name=name.upper(),
        kind=kind,
        value=number(value, 1, 100 if kind == "percent" else 10**6),
        expires=expires,
        limit=number(total),
        personal=number(per, 1, number(total)),
        minimum=number(minimum, 0),
    )


def verified_reward(db, buyer, external_id, paid):
    if (
        not buyer.parent
        or buyer.id <= 0
        or buyer.parent <= 0
        or buyer.parent == buyer.id
        or buyer.blocked
    ):
        raise ValueError
    if (
        not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", external_id)
        or not 1 <= paid <= 1000000
    ):
        raise ValueError
    if any(
        a.action == "reward" and a.details["args"][0] == external_id.upper()
        for a in db.all(Audit)
    ):
        raise ValueError
    parent = db[User][buyer.parent]
    reward = percent(paid, tier(db, parent, True)[0][2])
    if not reward or parent.blocked:
        raise ValueError
    return [external_id.upper(), buyer.id, paid, parent.id, reward]


def apply(db, admin, action, reason):
    kind, *a = action
    if kind == "setting":
        k, val = a
        db[Config][1].values = {**db.cfg, k: setting(db.cfg, k, val)}
    elif kind == "start_link":
        code, body = a
        links = dict(db.cfg["start_links"])
        if body is None:
            links.pop(code, None)
        else:
            links[code] = body
        db[Config][1].values = {**db.cfg, "start_links": links}
        a = [code]
    elif kind == "batch":
        pid, name, price, files = a
        if not isinstance(files, list) or not 1 <= len(files) <= 500:
            raise ValueError
        p = (
            db[Product][pid]
            if pid
            else db.add(
                Product,
                name=name,
                price=price,
                description=DESCRIPTION,
                license=LICENSE,
            )
        )
        p.price = price
        for file in files:
            db.add(Unit, pid=p.id, archive=file)
        a = [pid, name, price, len(files)]
    elif kind == "product":
        pid, k, val = a
        p = db[Product][pid]
        if k == "stock":
            left = units(db, p)
            for x in left[val:]:
                x.retired = True
            if val > len(left):
                raise ValueError
        else:
            setattr(p, k, val)
    elif kind == "user":
        uid, k, val = a
        u = db[User][uid]
        if k == "blocked":
            u.blocked = val
        else:
            if u.cash + val < 0:
                raise ValueError
            u.cash += val
            log(db, u, "adjust", val)
    elif kind == "refund":
        refund(db, db[Order][a[0]])
    elif kind == "reward":
        if a != verified_reward(db, db[User][a[1]], a[0], a[2]):
            raise ValueError
        parent = db[User][a[3]]
        credit_ref(parent, a[4])
        log(db, parent, "reward", a[4])
    elif kind == "pay":
        p = db[Payment][a[0]]
        if a[1:] != [p.uid, p.amount, p.cents]:
            raise ValueError
        approve(db, p, admin)
    elif kind == "convert":
        bill = db[RocketInvoice][a[0]]
        if time() > a[4] or bill.uid != a[1] or converted(bill.cents, a[2]) != a[3]:
            raise ValueError
        credit(db, bill, a[2])
    elif kind == "payment":
        p = db[Payment][a[0]]
        resolve(db, db[User][p.uid], p, a[1])
    elif kind == "ticket":
        db[Ticket][a[0]].status = a[1]
    elif kind == "review":
        db[Review][a[0]].status = a[1]
    elif kind == "promo":
        pid, s = a
        data = promo_values(s)
        if pid:
            for k, val in data.items():
                setattr(db[Promo][pid], k, val)
        else:
            db.add(Promo, **data)
    elif kind == "toggle":
        db[Promo][a[0]].active = a[1]
    else:
        raise ValueError
    db.add(Audit, uid=admin.id, action=kind, reason=reason, details={"args": a})
