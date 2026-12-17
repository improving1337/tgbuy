from .catalog import units
from .finance import credit_ref, eligible, grant, log
from .loyalty import percent, tier
from .models import Activation, Order, Product, User, now


def quote(db, u, p, n):
    if n <= 0:
        raise ValueError
    total = n * p.price
    name, _, rate = tier(db, u)[0]
    discount = percent(total, rate)
    label = f"{rate / 100:g}%".replace(".", ",")
    promo = 0
    for a, c in eligible(db, u, total):
        if c.kind == "bonus":
            continue
        saving = (
            percent(total, c.value * 100)
            if c.kind == "percent"
            else min(total, c.value)
        )
        if saving > discount:
            discount, label, promo = saving, c.name, a.id
    return dict(
        uid=u.id,
        pid=p.id,
        name=p.name,
        price=p.price,
        qty=n,
        discount=discount,
        label=label,
        amount=total - discount,
        promo=promo,
    )


def draft(db, u, p, n):
    o = db.add(Order, **quote(db, u, p, n))
    o.status = check(db, u, p, o)
    return o


def checkout_funds(db, u):
    # A simulated delivery cannot consume real deposits or withdrawable rewards.
    return u.total if db.cfg.get("wallet_testnet") is True else u.bonus


def check(db, u, p, o):
    if p.status != "visible" or len(units(db, p)) < o.qty:
        return "sold"
    if o.amount > checkout_funds(db, u):
        return "short"
    if any(getattr(o, k) != v for k, v in quote(db, u, p, o.qty).items()):
        return "error"
    return "pending"


def complete(db, u, o):
    if o.uid != u.id or o.status != "pending":
        return
    p = db[Product][o.pid]
    o.status = check(db, u, p, o)
    if o.status != "pending":
        return
    o.cash = min(o.amount, u.cash) if db.cfg.get("wallet_testnet") is True else 0
    u.cash -= o.cash
    bonus = min(u.bonus, o.amount - o.cash)
    u.bonus -= bonus
    o.ref = o.amount - o.cash - bonus
    u.ref -= o.ref
    if o.promo:
        db[Activation][o.promo].used = True
    for a, c in eligible(db, u, o.price * o.qty):
        if c.kind == "bonus":
            grant(db, u, a, c)
            break
    for unit in units(db, p)[: o.qty]:
        unit.delivery = o.id
    o.status = "done"
    o.finished = now()
    log(db, u, "buy", -o.amount, o.id)
    if u.parent and u.parent != u.id and o.cash:
        parent = db[User][u.parent]
        o.reward = percent(o.cash, tier(db, parent, True)[0][2])
        credit_ref(parent, o.reward)
        if o.reward:
            log(db, parent, "reward", o.reward, o.id)


def refund(db, o):
    if o.id <= db.cfg.get("last_demo_order", 0) or o.status != "done":
        raise ValueError
    u = db[User][o.uid]
    u.cash += o.cash
    u.bonus += o.amount - o.cash - o.ref
    credit_ref(u, o.ref)
    log(db, u, "refund", o.amount, o.id)
    if o.reward:
        parent = db[User][u.parent]
        credit_ref(parent, -o.reward)
        log(db, parent, "reward", -o.reward, o.id)
    o.status = "refunded"
