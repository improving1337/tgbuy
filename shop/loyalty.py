from .models import Entry, Order, User

DISCOUNTS = [
    ["Standard", 0, 0],
    ["Bronze", 1000, 200],
    ["Silver", 3000, 300],
    ["Gold", 4000, 400],
    ["Platinum", 5000, 500],
]
REFERRALS = [["Bronze", 0, 500], ["Silver", 1000, 750], ["Gold", 3000, 1000]]


def percent(amount, bps):
    return (amount * bps + 5000) // 10000


def level(levels, value):
    idx = max(i for i, (_, threshold, _) in enumerate(levels) if value >= threshold)
    return levels[idx], levels[idx + 1] if idx + 1 < len(levels) else None


def completed(db, u=None):
    return [
        o
        for o in db.all(Order)
        if o.id > db.cfg.get("last_demo_order", 0)
        and o.status == "done"
        and (u is None or o.uid == u.id)
    ]


def spent(db, u):
    return sum(o.amount for o in completed(db, u))


def earned(db, u):
    return sum(
        e.amount
        for e in db.all(Entry)
        if e.id > db.cfg.get("last_demo_entry", 0)
        and e.uid == u.id
        and e.kind == "reward"
    )


def tier(db, u, ref=False):
    return level(
        db.cfg["refs" if ref else "tiers"], earned(db, u) if ref else spent(db, u)
    )


def invites(db, u):
    ids = {x.id for x in db.all(User) if x.parent == u.id}
    return len(ids), len(
        ids
        & {
            x.uid
            for x in db.all(Entry)
            if x.kind == "deposit" and x.id > db.cfg.get("last_demo_entry", 0)
        }
    )
