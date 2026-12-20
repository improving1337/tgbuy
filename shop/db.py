from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config as MigrationConfig
from sqlalchemy import event, select, text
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
    RocketInvoice,
    Ticket,
    Audit,
)


if engine.dialect.name == "sqlite":

    @event.listens_for(engine.sync_engine, "connect")
    def sqlite_settings(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=30000")


async def migrate():
    def upgrade(connection):
        cfg = MigrationConfig()
        cfg.set_main_option(
            "script_location",
            str(Path(__file__).with_name("migrations")).replace("%", "%%"),
        )
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "head")

    async with engine.begin() as conn:
        if conn.dialect.name == "sqlite":
            await conn.execute(text("BEGIN IMMEDIATE"))
        await conn.run_sync(upgrade)


@asynccontextmanager
async def write_session():
    async with sessions.begin() as session:
        if session.get_bind().dialect.name == "sqlite":
            await session.execute(text("BEGIN IMMEDIATE"))
        else:
            await session.execute(text("SELECT pg_advisory_xact_lock(749112)"))
        yield session


class Store:
    """Small demo dataset, one consistent snapshot per interaction."""

    def __init__(self):
        self.reward_notice = None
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
    async with write_session() as session:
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
