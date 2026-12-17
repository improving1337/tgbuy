from .integrations import gateway
from .models import Activation, Entry, Payment, Promo, now


def log(db, u, kind, amount, source=0):
    db.add(Entry, uid=u.id, kind=kind, amount=amount, source=source)


def credit_ref(u, amount):
    net = u.ref + amount - u.debt
    u.ref = max(net, 0)
    u.debt = max(-net, 0)


def reserve(db, u):
    return sum(
        p.amount
        for p in db.all(Payment)
        if p.uid == u.id
        and p.kind == "withdraw"
        and p.status in ("waiting", "processing")
    )


def invoice(db, u, n):
    return db.add(Payment, uid=u.id, amount=n, fee=gateway.fee(n, db.cfg))


def settle(db, u, p, state):
    if p.uid != u.id or p.kind != "deposit" or p.status != "waiting":
        return
    state = gateway.result(p, state)
    p.status = state
    if state == "paid":
        u.cash += p.amount
        log(db, u, "deposit", p.amount, p.id)


def withdraw(db, u, n):
    if not db.cfg["wmin"] <= n <= min(db.cfg["wmax"], u.ref):
        raise ValueError
    p = db.add(Payment, uid=u.id, amount=n, kind="withdraw")
    u.ref -= n
    log(db, u, "withdraw", -n, p.id)
    return p


def resolve(db, u, p, state):
    if (
        p.uid != u.id
        or p.kind != "withdraw"
        or p.status not in ("waiting", "processing")
    ):
        raise ValueError
    if state not in ("processing", "paid", "reject", "cancel"):
        raise ValueError
    if state == "paid" and u.debt:
        raise ValueError
    if state in ("cancel", "reject"):
        credit_ref(u, p.amount)
        log(db, u, "release", p.amount, p.id)
    p.status = state


def activate(db, u, name):
    p = next(
        (
            x
            for x in db.all(Promo)
            if x.name == name.upper() and x.active and x.expires > now()
        ),
        None,
    )
    if not p:
        raise ValueError
    uses = [a for a in db.all(Activation) if a.code == p.id]
    if len(uses) >= p.limit or sum(a.uid == u.id for a in uses) >= p.personal:
        raise ValueError
    a = db.add(Activation, code=p.id, uid=u.id)
    if p.kind == "bonus" and not p.minimum:
        grant(db, u, a, p)
    return p


def grant(db, u, a, p):
    u.bonus += p.value
    log(db, u, "promo", p.value, p.id)
    a.used = True


def eligible(db, u, total):
    for a in db.all(Activation):
        p = db[Promo][a.code]
        if (
            a.uid == u.id
            and not a.used
            and p.active
            and p.expires > now()
            and total >= p.minimum
        ):
            yield a, p
