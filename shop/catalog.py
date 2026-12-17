from collections import Counter

from .loyalty import completed
from .models import Product, Unit


def units(db, p):
    return [
        x
        for x in db.all(Unit)
        if x.pid == p.id and x.archive and not x.delivery and not x.retired
    ]


def catalog(db, f):
    stock = Counter(
        x.pid for x in db.all(Unit) if x.archive and not x.delivery and not x.retired
    )
    purchases = Counter(o.pid for o in completed(db))
    items = [
        p
        for p in db.all(Product)
        if p.status == "visible"
        and (stock[p.id] or not f.get("stock", True))
        and f.get("min", 0) <= p.price <= f.get("max", 10**12)
    ]
    key = [
        lambda p: -purchases[p.id],
        lambda p: p.price,
        lambda p: -p.price,
        lambda p: -p.id,
        lambda p: -stock[p.id],
    ][f.get("sort", 0)]
    return sorted(items, key=key), stock


def page(items, index, size=10):
    pages = max(1, (len(items) + size - 1) // size)
    i = max(0, min(index, pages - 1))
    return items[i * size : (i + 1) * size], i, pages
