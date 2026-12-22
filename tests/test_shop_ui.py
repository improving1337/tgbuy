from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.types import CallbackQuery
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shop import bot, channels, cryptobot, db
from shop.config import settings
from shop.controller import interact
from shop.deposits import synchronize
from shop.keyboards import inline_keyboard
from shop.models import Config, Entry, Order, Product, RocketInvoice, Unit, User
from shop.seed import initialize
from shop.ui.base import home
from shop.ui.buy import buy
from shop.ui.deposits import deposits, detail, preview


def setup_shop(store):
    initialize(store)
    store[Config][1].values = {**store.cfg, "low": 10}
    buyer = store.add(User, id=123, name="Test", cash=100)
    item = store.add(
        Product, name="A & B", price=350, description="Описание", license=""
    )
    store.add(Unit, pid=item.id, archive={"text": "test delivery"})
    return buyer, item


class ShopViews(TestCase):
    def setUp(self):
        self.store = db.Store()
        self.user, self.item = setup_shop(self.store)
        self.enterContext(patch.object(settings, "xrocket_testnet", False))
        self.enterContext(patch.object(channels, "connected", return_value=True))

    def test_start_price_referrals_and_links(self):
        store = self.store
        self.user.filters = {"min": 1000}
        for price, status in [(20, "hidden"), (30, "archive"), (180, "visible")]:
            p = store.add(
                Product,
                name=str(price),
                price=price,
                status=status,
                description="",
                license="",
            )
            store.add(Unit, pid=p.id, archive={"text": "demo"})
        store.add(Product, name="Empty", price=1, description="", license="")
        store.add(Entry, uid=123, kind="reward", amount=1000)
        v = home(store, self.user, "<Александр>")
        self.assertIn("Аккаунты от 180 ₽", v.text)
        self.assertIn("&lt;Александр&gt;", v.text)
        self.assertIn("7,5%", v.text)
        self.assertIn("+75 ₽", v.text)
        self.assertEqual([r[0][1][0] for r in v.rows], ["catalog", "services", "refs"])
        for x in store.all(Unit):
            x.retired = True
        self.assertNotIn("Аккаунты от", home(store, self.user, "Test").text)
        screen, error = interact(
            store, 456, "Friend", "/start ref_123", None, set(), "test"
        )
        self.assertIsNone(error)
        self.assertEqual(store[User][456].parent, 123)
        self.assertTrue(screen["rows"])

    def test_custom_amount(self):
        for method in channels.METHODS:
            v = deposits(self.store, self.user, "xfund", [method, None], None)
            self.assertIn("От 10 ₽", v.text)
            self.assertIn("50", v.text)
            self.assertEqual(len(v.rows), 1)
            retry = deposits(self.store, self.user, "xfund", [method, None], "9")
            self.assertEqual(retry.input, v.input)
        for text in ("50", "50р", "50 ₽"):
            v = deposits(self.store, self.user, "xfund", ["cryptobot", None], text)
            bill = self.store[RocketInvoice][v.request[1]]
            self.assertEqual((bill.rubles, bill.cents), (50, 5150))
            self.assertIsNone(bill.checkout_id)

    def test_rate_methods_keep_order(self):
        buy(self.store, self.user, "quantity", [1, 0, 1], None)
        with (
            patch.object(settings, "xrocket_token", True),
            patch.object(settings, "wallet_address", "test"),
        ):
            for method in ("ton", "xrocket"):
                v = deposits(self.store, self.user, "xfund", [method, 1, 250], None)
                _, purpose, n = v.request
                view = preview(self.store, self.user, purpose, n, "90", v.checkout_id)
                bill = list(self.store.all(RocketInvoice))[-1]
                self.assertEqual(bill.checkout_id, 1)
                self.assertEqual(bill.method, method)
                if method == "ton":
                    self.assertIn("GRAM", view.text)
                else:
                    bill.status, bill.link = "active", "https://t.me/xrocket"
                    self.assertIn("USDT", detail(self.store, self.user, bill.id).text)

    def test_sold_during_top_up(self):
        buy(self.store, self.user, "quantity", [1, 0, 1], None)
        deposits(self.store, self.user, "xfund", ["cryptobot", 1, 250], None)
        bill = self.store[RocketInvoice][1]
        bill.status, bill.provider_id = "paid", "cryptobot:42"
        from shop.deposits import credit

        credit(self.store, bill)
        self.store[Unit][1].retired = True
        v = detail(self.store, self.user, 1, follow=True)
        self.assertIn("Деньги не списаны", v.text)
        self.assertEqual(self.user.total, 350)
        self.assertEqual(self.store[Order][1].status, "sold")

    def test_small_shortfall(self):
        self.user.cash = 345
        v = buy(self.store, self.user, "quantity", [1, 0, 1], None)
        self.assertIn("5 ₽", v.text)
        self.assertIn("10 ₽", v.rows[0][0][0])


class PaymentFlow(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        self.enterContext(patch.object(db, "engine", engine))
        self.enterContext(
            patch.object(
                db, "sessions", async_sessionmaker(engine, expire_on_commit=False)
            )
        )
        self.enterContext(patch.object(settings, "xrocket_testnet", False))
        self.enterContext(patch.object(cryptobot, "enabled", return_value=True))
        self.api = self.enterContext(patch.object(cryptobot, "request"))
        self.panel = self.enterContext(patch.object(bot, "show_panel"))
        self.msg = MagicMock()
        self.msg.from_user = SimpleNamespace(
            id=123, username="test", first_name="Иван", full_name="Иван"
        )
        self.msg.chat.id = 123
        self.msg.edit_reply_markup = AsyncMock()
        self.msg.answer = AsyncMock(return_value=SimpleNamespace(message_id=5))
        self.msg.document = None
        self.update = 0
        await db.migrate()
        await db.migrate()
        async with db.transaction() as s:
            setup_shop(s)
        await self.step("/start")
        await self.step("catalog")
        await self.step("card")
        await self.step("quantity")
        self.assertIn("250 ₽", self.screen["text"])
        await self.step("deposit")

        async def create(method, **params):
            self.remote = {
                "invoice_id": 42,
                "currency_type": "fiat",
                "fiat": "RUB",
                "amount": params["amount"],
                "payload": params["payload"],
                "status": "active",
                "bot_invoice_url": "https://t.me/CryptoBot?start=IV_test",
            }
            return self.remote

        self.api.side_effect = create
        await self.step("xfund", arg="cryptobot")
        self.assertIn("257,50 ₽", self.screen["text"])
        self.assertIn("7,50 ₽", self.screen["text"])
        self.api.side_effect = None
        self.api.return_value = {"items": [dict(self.remote, status="paid")]}

    async def step(self, key, arg=None, last=False):
        self.update += 1
        if key.startswith("/"):
            event = self.msg
            event.text = key
        else:
            event = MagicMock(spec=CallbackQuery)
            event.answer = AsyncMock()
            event.from_user = self.msg.from_user
            event.message = self.msg
            if key.startswith("resume:"):
                event.data = key
            else:
                kb = inline_keyboard(self.screen, {}, False)
                event.data = list(
                    kb.inline_keyboard[i][j].callback_data
                    for i, row in enumerate(self.screen["rows"])
                    for j, (_, path, _) in enumerate(row)
                    if path[0] == key and (arg is None or path[1] == arg)
                )[-1 if last else 0]
        self.panel.reset_mock()
        await bot.handle(event, SimpleNamespace(update_id=self.update), "testbot")
        self.panel.assert_awaited_once()
        self.screen = self.panel.await_args.args[2]

    async def test_check_pay_and_download_again(self):
        await self.step("xcheck")
        self.assertIn("Оформление покупки", self.screen["text"])
        await self.step("confirm")
        self.assertIn("Товар отправлен", self.screen["text"])
        await self.step("download")
        self.assertEqual(self.msg.answer.await_count, 2)
        async with db.transaction() as s:
            self.assertEqual(len(s[Order]), 1)
            self.assertEqual(s[User][123].cash, 0)
            self.assertEqual(s[Unit][1].delivery, 1)
            self.assertEqual(len([x for x in s.all(Entry) if x.kind == "buy"]), 1)

    async def test_background_payment_new_price(self):
        with patch("shop.deposits.notice") as notice:
            await synchronize(1, 123, "check", bot=self.msg.bot)
            cb = (
                notice.await_args.kwargs["markup"](True)
                .inline_keyboard[0][0]
                .callback_data
            )
        async with db.transaction() as s:
            s[Product][1].price = 300
            with self.assertRaises(ValueError):
                detail(s, User(id=456, name="Other"), 1, follow=True)
        await self.step(cb)
        self.assertIn("300 ₽", self.screen["text"])
        async with db.transaction() as s:
            self.assertEqual(s[User][123].cash, 350)
        await self.step("confirm")
        async with db.transaction() as s:
            self.assertEqual(s[User][123].cash, 50)

    async def test_failed_delivery_does_not_claim_success(self):
        await self.step("xcheck")
        with patch.object(bot, "send_order", return_value=False):
            await self.step("confirm")
        self.assertNotIn("Товар отправлен", self.screen["text"])
        self.assertIn("Не удалось отправить", self.screen["text"])
        await self.step("download")
        self.assertIn("Товар отправлен", self.screen["text"])

    async def test_services_profile_and_referrals(self):
        await self.step("/start")
        await self.step("services")
        await self.step("profile")
        await self.step("refs")
        self.assertIn("https://t.me/testbot?start=ref_123", self.screen["text"])
        self.assertNotIn("Прогресс", self.screen["text"])
        await self.step("levels")
        self.assertIn("Прогресс", self.screen["text"])
        await self.step("/menu")
        self.assertTrue(self.screen["reply"])

    async def test_multiple_units(self):
        async with db.transaction() as s:
            s.add(Unit, pid=1, archive={"text": "second delivery"})
            s[User][123].cash = 700
        await self.step("/start")
        await self.step("catalog")
        await self.step("card")
        self.assertIn("Купить несколько", self.screen["rows"][1][0][0])
        await self.step("quantity", last=True)
        await self.step("quantity", last=True)
        self.assertIn("700 ₽", self.screen["text"])
        await self.step("confirm")
        self.assertEqual(self.msg.answer.await_count, 2)
        async with db.transaction() as s:
            self.assertEqual(s[User][123].cash, 0)
