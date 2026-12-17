from contextlib import asynccontextmanager

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .config import settings
from .models import (
    Activation,
    Audit,
    Config,
    Entry,
    Order,
    Payment,
    Product,
    Promo,
    Review,
    RocketInvoice,
    Ticket,
    Unit,
    User,
)

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
sessions = async_sessionmaker(engine, expire_on_commit=False)
tables = (
    Config,
    User,
    Product,
    Order,
    Unit,
    Payment,
    Entry,
    Promo,
    Activation,
    Review,
    RocketInvoice,
    Ticket,
    Audit,
)


class Store:
    """Small demo dataset, one consistent snapshot per interaction."""

    def __init__(self):
        self.rows = {t: {} for t in tables}

    def __getitem__(self, t):
        return self.rows[t]

    def all(self, t):
        return self[t].values()

    def add(self, t, **values):
        values.setdefault("id", max(self[t], default=0) + 1)
        obj = t(**values)
        self[t][obj.id] = obj
        return obj

    @property
    def cfg(self):
        return self[Config][1].values


@asynccontextmanager
async def transaction():
    async with sessions.begin() as session:
        await session.execute(text("SELECT pg_advisory_xact_lock(749112)"))
        db = Store()
        initial = {}
        for t in tables:
            db.rows[t] = {
                x.id: x for x in await session.scalars(select(t).order_by(t.id))
            }
            initial[t] = set(db[t])
        yield db
        for t in tables:
            new = db[t].keys() - initial[t]
            if new:
                objects = [db[t][i] for i in sorted(new)]
                session.add_all(objects)
                await session.flush(objects)
