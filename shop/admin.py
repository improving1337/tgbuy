import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from time import time

from . import channels
from .catalog import units
from .config import settings
from .deposits import credit
from .finance import approve, converted, log, resolve
from .icons import ICONS
from .models import (
    Audit,
    Config,
    Order,
    Payment,
    Product,
    Promo,
    RocketInvoice,
    Ticket,
    Unit,
    User,
    now,
)
from .orders import refund
from .ui.base import number
from .ui.texts import DEFAULTS, LICENSE, PAGES, TYPES
from .uploads import product_format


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
    elif kind == "project":
        pid, name, url = a
        projects = {p["id"]: p for p in db.cfg.get("projects", [])}
        if url is None:
            projects.pop(pid, None)
        else:
            projects[pid] = dict(id=pid, name=name, url=url)
        db[Config][1].values = {**db.cfg, "projects": list(projects.values())}
    elif kind == "batch":
        pid, name, price, files, *extra = a
        options = extra[0] if extra else {}
        if not isinstance(files, list) or not 1 <= len(files) <= 500:
            raise ValueError
        p = (
            db[Product][pid]
            if pid
            else db.add(
                Product,
                name=name,
                price=price,
                description=options.get("description", ""),
                after_purchase=options.get("after_purchase", ""),
                license=LICENSE,
            )
        )
        p.price = price
        current = [unit.archive for unit in units(db, p)]
        if (
            not current
            or p.format == product_format(current)
            or product_format(files) != product_format(current)
        ):
            p.format = product_format(current + files)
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
    elif kind == "manual":
        p = db[Payment][a[0]]
        state = a[1]
        owner = db[User][p.uid]
        if (
            p.method != "ton"
            or p.kind != "withdraw"
            or admin.id not in settings.admin_ids
            or p.testnet != settings.xrocket_testnet
            or p.status not in ("waiting", "processing")
            or p.operator not in (None, admin.id)
        ):
            raise ValueError
        if (
            state == "processing"
            and p.status == "waiting"
            and not owner.blocked
            and not owner.debt
            and channels.enabled(db.cfg, "ton")
        ):
            p.operator = admin.id
            p.status = "processing"
        elif state == "paid" and p.status == "processing" and p.operator == admin.id:
            p.status = "paid"
        elif state == "reject":
            resolve(db, owner, p, "reject")
        else:
            raise ValueError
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
        if p.method == "ton":
            raise ValueError
        resolve(db, db[User][p.uid], p, a[1])
    elif kind == "ticket":
        db[Ticket][a[0]].status = a[1]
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
