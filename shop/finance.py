from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP, Decimal
from uuid import uuid4

from . import cards, channels
from .config import settings
from .loyalty import percent
from .models import Activation, Entry, Payment, Promo, User, now


def log(db, u, kind, amount, source=0):
    db.add(Entry, uid=u.id, kind=kind, amount=amount, source=source)


def credit_ref(u, amount, bank=0, ton=0):
    before = u.ref
    net = u.ref + amount - u.debt
    u.ref = max(net, 0)
    u.debt = max(-net, 0)
    # bank_ref is a subset of ref. Legacy reversals consume xRocket first.
    added = max(0, u.ref - before)
    u.ton_ref = min(u.ref, u.ton_ref + min(ton, added))
    u.bank_ref = min(u.ref - u.ton_ref, u.bank_ref + min(bank, max(0, added - ton)))


def reserve(db, u):
    return sum(
        p.amount
        for p in db.all(Payment)
        if p.uid == u.id
        and p.kind == "withdraw"
        and p.status in ("waiting", "processing", "sending")
    )


def quote(c, n, rate, out=False):
    fee = 0 if out else percent(n * 100, c["fee"])
    cents = int(
        (Decimal(n * 100 + fee) / Decimal(rate)).to_integral_value(
            rounding=ROUND_DOWN if out else ROUND_CEILING
        )
    )
    if cents < 1:
        raise ValueError
    return fee, cents


def converted(cents, rate):
    return int(
        (Decimal(cents) * Decimal(rate) / 100).to_integral_value(rounding=ROUND_HALF_UP)
    )


def withdraw(db, u, n, rate, method="xrocket", sealed=None, last=None):
    if (
        n > channels.balances(db.cfg, u).get(method, 0)
        or u.id <= 0
        or u.blocked
        or u.debt
        or not db.cfg["wmin"] <= n <= min(db.cfg["wmax"], u.ref)
    ):
        raise ValueError
    cents = None
    if method == "card":
        cards.unseal(sealed, u.id, n, last)
        u.bank_ref -= n
    elif method == "ton":
        u.ton_ref -= n
    else:
        _, cents = quote(db.cfg, n, rate, True)
    p = db.add(
        Payment,
        uid=u.id,
        amount=n,
        kind="withdraw",
        method=method,
        recipient=u.name if method == "ton" else None,
        sealed_card=sealed,
        last_four=last,
        reference=uuid4().hex,
        rate=rate,
        cents=cents,
        testnet=settings.xrocket_testnet,
    )
    u.ref -= n
    log(db, u, "withdraw", -n, p.id)
    return p


def release(db, p, status):
    p.sealed_card = None
    credit_ref(
        db[User][p.uid],
        p.amount,
        p.amount if p.method == "card" else 0,
        p.amount if p.method == "ton" else 0,
    )
    log(db, db[User][p.uid], "release", p.amount, p.id)
    p.status = status


def resolve(db, u, p, state):
    if (
        p.uid != u.id
        or p.kind != "withdraw"
        or not p.reference
        or p.testnet != settings.xrocket_testnet
        or p.status not in ("waiting", "processing")
    ):
        raise ValueError
    if state in ("cancel", "reject"):
        release(db, p, state)
    elif state == "processing":
        p.status = state
    else:
        raise ValueError


def approve(db, p, admin):
    user = db[User][p.uid]
    if (
        p.method == "ton"
        or not channels.enabled(db.cfg, p.method)
        or user.id <= 0
        or user.blocked
        or user.debt
        or admin.id not in settings.admin_ids
        or not p.reference
        or p.kind != "withdraw"
        or p.testnet != settings.xrocket_testnet
        or p.status not in ("waiting", "processing")
    ):
        raise ValueError
    if p.method == "card":
        cards.unseal(p.sealed_card, p.uid, p.amount, p.last_four)
    # Persist the irreversible transition before the only permitted POST.
    p.status = "sending"
    p.checked_at = now()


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


def from_usdt(c, cents, rate):
    if cents < 1:
        raise ValueError
    # Explicit USDT input fixes the amount charged. The wallet holds whole RUB.
    gross_kopecks = Decimal(cents) * Decimal(rate)
    net = int(
        (gross_kopecks * 100 / (10000 + c["fee"])).to_integral_value(
            rounding=ROUND_HALF_UP
        )
    )
    if not c["low"] <= net <= c["high"]:
        raise ValueError
    return net, percent(net * 100, c["fee"])
