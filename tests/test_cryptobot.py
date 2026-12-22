from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shop import channels, cryptobot, db
from shop.config import settings
from shop.deposits import synchronize
from shop.models import RocketInvoice, User
from shop.seed import initialize
from shop.ui.deposits import deposits, detail


class CryptoBotTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        self.enterContext(patch.object(db, "engine", engine))
        self.enterContext(patch.object(db, "sessions", async_sessionmaker(
            engine, expire_on_commit=False
        )))
        self.enterContext(patch.object(settings, "xrocket_testnet", False))
        self.enterContext(patch.object(settings, "cryptobot_token", None))
        self.enterContext(patch.object(cryptobot, "enabled", return_value=True))
        self.api = self.enterContext(patch.object(cryptobot, "request"))
        await db.migrate()
        async with db.transaction() as store:
            initialize(store)
            initialize(store)
            user = store.add(User, id=12345, name="Test")
            self.assertEqual(store.cfg["payment_order"].count("cryptobot"), 1)
            self.assertNotIn("cryptobot", channels.balances(store.cfg, user))
            view = deposits(store, user, "xbank", ["cryptobot", 101], None)
            _, self.id, action = view.request
            self.assertEqual(action, "create")
            bill = store[RocketInvoice][self.id]
            self.assertEqual((bill.cents, bill.fee_kopecks), (10403, 303))
            self.remote = dict(
                invoice_id=42, currency_type="fiat", fiat="RUB", amount="104.03",
                payload=bill.reference, status="active",
                bot_invoice_url="https://t.me/CryptoBot?start=IV_example",
            )
        self.api.return_value = self.remote
        self.assertTrue(await synchronize(self.id, 12345, "create"))
        self.api.assert_awaited_once_with(
            "createInvoice", currency_type="fiat", fiat="RUB",
            amount="104.03", payload=self.remote["payload"], expires_in=900,
        )
        async with db.transaction() as store:
            self.assertTrue(detail(store, store[User][12345], self.id).rows)

    async def test_credit_once(self):
        self.api.return_value = {"items": [dict(self.remote, status="paid")]}
        for _ in range(2):
            self.assertTrue(await synchronize(self.id, 12345, "check"))
        self.api.assert_awaited_with("getInvoices", invoice_ids="42")
        async with db.transaction() as store:
            self.assertEqual(store[User][12345].cash, 101)
            self.assertIsNotNone(store[RocketInvoice][self.id].credited_at)

    async def test_reject_mismatch(self):
        for change in (dict(amount="101"), dict(fiat="USD"), dict(payload="other"),
                       dict(invoice_id=43), dict(currency_type="crypto")):
            self.api.return_value = {"items": [dict(self.remote, status="paid", **change)]}
            self.assertFalse(await synchronize(self.id, 12345, "check"))
        async with db.transaction() as store:
            self.assertEqual(store[User][12345].cash, 0)

    async def test_expired(self):
        self.api.return_value = {"items": [dict(self.remote, status="expired")]}
        self.assertTrue(await synchronize(self.id, 12345, "check"))
        async with db.transaction() as store:
            self.assertEqual(store[User][12345].cash, 0)
            self.assertEqual(store[RocketInvoice][self.id].status, "expired")
