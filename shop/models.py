from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass
from sqlalchemy.orm import mapped_column as col


def now():
    return datetime.now(UTC).replace(tzinfo=None)


class Base(MappedAsDataclass, DeclarativeBase, kw_only=True):
    type_annotation_map = {int: BigInteger, dict: JSON, list: JSON}


class Record(Base):
    __abstract__ = True
    id: Mapped[int] = col(primary_key=True, autoincrement=False)
    date: Mapped[datetime] = col(default_factory=now)


class Config(Record):
    __tablename__ = "config"
    values: Mapped[dict]
    seeded: Mapped[bool] = col(default=False)


class User(Record):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("cash>=0 and bonus>=0 and ref>=0 and debt>=0"),)
    name: Mapped[str]
    parent: Mapped[int | None] = col(ForeignKey("users.id"), default=None)
    cash: Mapped[int] = col(default=0)
    legacy_demo: Mapped[dict | None] = col(default=None)
    display_name: Mapped[str | None] = col(default=None)
    bonus: Mapped[int] = col(default=0)
    ref: Mapped[int] = col(default=0)
    ton_ref: Mapped[int] = col(default=0)
    bank_ref: Mapped[int] = col(default=0)
    debt: Mapped[int] = col(default=0)
    blocked: Mapped[bool] = col(default=False)
    visits: Mapped[list] = col(default_factory=lambda: [now().date().isoformat()])
    seen: Mapped[datetime] = col(default_factory=now)
    filters: Mapped[dict] = col(default_factory=dict)
    screen: Mapped[dict] = col(default_factory=dict)
    panels: Mapped[dict] = col(default_factory=dict)
    update: Mapped[int] = col(default=0)

    @property
    def total(self):
        return self.cash + self.ref + self.bonus


class Product(Record):
    __tablename__ = "products"
    name: Mapped[str] = col(unique=True)
    price: Mapped[int]
    description: Mapped[str]
    after_purchase: Mapped[str] = col(default="")
    license: Mapped[str]
    format: Mapped[str] = col(default="ZIP")
    status: Mapped[str] = col(default="visible")


class Order(Record):
    __tablename__ = "orders"
    uid: Mapped[int] = col(ForeignKey("users.id"))
    pid: Mapped[int] = col(ForeignKey("products.id"))
    name: Mapped[str]
    price: Mapped[int]
    qty: Mapped[int]
    discount: Mapped[int]
    label: Mapped[str]
    amount: Mapped[int]
    promo: Mapped[int] = col(default=0)
    cash: Mapped[int] = col(default=0)
    ref: Mapped[int] = col(default=0)
    ton_ref: Mapped[int] = col(default=0)
    bank_ref: Mapped[int] = col(default=0)
    reward: Mapped[int] = col(default=0)
    status: Mapped[str] = col(default="pending")
    finished: Mapped[datetime | None] = col(default=None)


class Unit(Record):
    __tablename__ = "units"
    pid: Mapped[int] = col(ForeignKey("products.id"))
    delivery: Mapped[int | None] = col(ForeignKey("orders.id"), default=None)
    archive: Mapped[dict | None] = col(default=None)
    retired: Mapped[bool] = col(default=False)


class Payment(Record):
    __tablename__ = "payments"
    __table_args__ = (
        Index("uq_payout_reference", "reference", unique=True),
        Index("uq_payout_remote", "testnet", "provider_id", unique=True),
    )
    reference: Mapped[str | None] = col(default=None)
    provider_id: Mapped[str | None] = col(default=None)
    testnet: Mapped[bool | None] = col(default=None)
    rate: Mapped[str | None] = col(default=None)
    cents: Mapped[int | None] = col(default=None)
    checked_at: Mapped[datetime | None] = col(default=None)
    uid: Mapped[int] = col(ForeignKey("users.id"))
    amount: Mapped[int]
    fee: Mapped[int] = col(default=0)
    method: Mapped[str] = col(default="xrocket")
    operator: Mapped[int | None] = col(default=None)
    recipient: Mapped[str | None] = col(default=None)
    sealed_card: Mapped[str | None] = col(default=None, repr=False)
    last_four: Mapped[str | None] = col(default=None)
    kind: Mapped[str] = col(default="deposit")
    status: Mapped[str] = col(default="waiting")


class Entry(Record):
    __tablename__ = "ledger"
    uid: Mapped[int] = col(ForeignKey("users.id"))
    kind: Mapped[str]
    amount: Mapped[int]
    source: Mapped[int] = col(default=0)


class Promo(Record):
    __tablename__ = "promos"
    name: Mapped[str] = col(unique=True)
    kind: Mapped[str]
    value: Mapped[int]
    expires: Mapped[datetime]
    limit: Mapped[int]
    personal: Mapped[int]
    minimum: Mapped[int]
    active: Mapped[bool] = col(default=True)


class Activation(Record):
    __tablename__ = "activations"
    uid: Mapped[int] = col(ForeignKey("users.id"))
    code: Mapped[int] = col(ForeignKey("promos.id"))
    used: Mapped[bool] = col(default=False)


class Review(Record):
    __tablename__ = "reviews"
    oid: Mapped[int] = col(ForeignKey("orders.id"), unique=True)
    rating: Mapped[int]
    body: Mapped[str]
    status: Mapped[str] = col(default="moderation")


class Ticket(Record):
    __tablename__ = "tickets"
    uid: Mapped[int] = col(ForeignKey("users.id"))
    category: Mapped[str]
    oid: Mapped[int] = col(default=0)
    replies: Mapped[list] = col(default_factory=list)
    status: Mapped[str] = col(default="open")


class Audit(Record):
    __tablename__ = "audit"
    uid: Mapped[int]
    action: Mapped[str]
    reason: Mapped[str]
    details: Mapped[dict]


class RocketInvoice(Record):
    """A one-time invoice, quoted and posted to the wallet in RUB."""

    __tablename__ = "rocket_invoices"
    __table_args__ = (
        CheckConstraint("cents > 0", name="positive_invoice"),
        CheckConstraint(
            "status in ('creating','active','partially_paid','paid','expired','cancelled')"
        ),
        CheckConstraint(
            "status != 'paid' or (paid_at is not null and provider_id is not null)"
        ),
        UniqueConstraint("testnet", "provider_id"),
    )
    uid: Mapped[int] = col(ForeignKey("users.id"))
    reference: Mapped[str] = col(unique=True)
    testnet: Mapped[bool]
    cents: Mapped[int]
    provider_id: Mapped[str | None] = col(default=None)
    link: Mapped[str | None] = col(default=None)
    status: Mapped[str] = col(default="creating")
    paid_at: Mapped[datetime | None] = col(default=None)
    checked_at: Mapped[datetime | None] = col(default=None)

    rubles: Mapped[int | None] = col(default=None)
    fee_rub: Mapped[int | None] = col(default=None)
    fee_kopecks: Mapped[int | None] = col(default=None)
    rate: Mapped[str | None] = col(default=None)
    credited_at: Mapped[datetime | None] = col(default=None)
    method: Mapped[str] = col(default="xrocket")
    remind_at: Mapped[datetime | None] = col(default=None)
    bank_error: Mapped[str | None] = col(default=None)
    checkout_id: Mapped[int | None] = col(default=None)
