from dataclasses import asdict
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from aiogram.exceptions import TelegramBadRequest

from shop import channels, panels
from shop.db import Store
from shop.icons import ICONS, PREMIUM, SYMBOL, icon_id, render, section
from shop.keyboards import MENU_LABELS, inline_keyboard, reply_keyboard, resume_keyboard
from shop.models import Product, Unit, User
from shop.seed import initialize
from shop.ui.account import account
from shop.ui.base import View, home
from shop.ui.buy import buy
from shop.ui.deposits import deposits
from shop.ui.payments import systems
from shop.ui.start_links import greeting
from shop.ui.texts import MENU


def screen(view):
    return {**asdict(view), "token": "test"}


class IconTests(TestCase):
    def test_pack_and_roles(self):
        self.assertEqual(ICONS.keys(), SYMBOL.keys())
        for key in ICONS:
            self.assertRegex(icon_id(key, {}), r"^[0-9]{19}$")
        for glyph, identifier in PREMIUM.items():
            self.assertIn(f'emoji-id="{identifier}"', render(glyph))
        for title, key in [
            ("Личный кабинет", "user"),
            ("Настройки", "settings"),
            ("Проверить оплату", "refresh"),
            ("Пополнение баланса", "wallet"),
            ("История покупок", "history"),
            ("Реферальная программа", "group"),
            ("Поддержка", "support"),
            ("Персональная скидка", "tag"),
        ]:
            self.assertEqual(section(title), key)
        self.assertNotEqual(icon_id("refresh", {}), icon_id("search", {}))

    def test_html_literals_and_composite_emoji(self):
        literal = "<code>🔗💳</code><pre>👋\n💸</pre>👋🏻 👩‍💻 🏳️‍🌈"
        self.assertEqual(render(literal), literal)
        text = "<b>⚡️ Привет 👋</b> ✍️ ⏳ 💳 🧾 ⚙ 🛍️"
        result = render(text)
        self.assertEqual(result.count("<tg-emoji "), 8)
        self.assertEqual(render(result), result)
        self.assertNotIn("</tg-emoji>️", result)
        self.assertEqual(render(text, False), text)

    def test_old_and_new_keyboard_labels(self):
        for label, old, button in zip(
            MENU,
            ("📋", "🏠", "📢", "ℹ️", "❓"),
            [b for row in reply_keyboard({}, False).keyboard for b in row],
            strict=True,
        ):
            self.assertEqual(MENU_LABELS[old + " " + label], label)
            self.assertEqual(MENU_LABELS[button.text], label)
            self.assertIsNone(button.icon_custom_emoji_id)

    def test_catalog_stock_summary_and_plain_product_buttons(self):
        db = Store()
        initialize(db)
        u = db.add(User, id=1, name="Test", filters={"stock": False, "sort": 1})
        for name, price in [("A & B — Pro", 350), ("Basic", 1200)]:
            db.add(Product, name=name, price=price, license="", description="")
        for _ in range(3):
            db.add(Unit, pid=1, archive={"text": "demo"})
        db.add(Unit, pid=1, archive={"text": "old"}, retired=True)
        v = buy(db, u, "catalog", [], None)
        self.assertIn("Доступно позиций: <b>2</b>", v.text)
        self.assertIn("Всего товаров: <b>3</b>", v.text)
        self.assertIn("Сортировка: <b>", v.text)
        self.assertIn("<tg-emoji ", render(v.text))
        for premium in (True, False):
            rows = inline_keyboard(screen(v), {}, premium).inline_keyboard
            self.assertEqual(rows[0][0].text, "(3 шт.) A & B — Pro — 350 ₽")
            self.assertEqual(rows[1][0].text, "(0 шт.) Basic — 1 200 ₽")
            for row in rows[:2]:
                self.assertIsNone(row[0].icon_custom_emoji_id)
            for row in rows[2:]:
                for btn in row:
                    self.assertEqual(bool(btn.icon_custom_emoji_id), premium)
        u.filters = {"min": 400}
        empty = buy(db, u, "catalog", [], None)
        self.assertIn("Всего товаров: <b>0</b>", empty.text)
        self.assertIn("Доступно позиций: <b>0</b>", empty.text)

    def test_buyer_and_admin_keyboards(self):
        db = Store()
        initialize(db)
        u = db.add(User, id=1, name="Test", cash=10)
        p = db.add(Product, name="Test", price=350, license="", description="Test")
        for _ in range(2):
            db.add(Unit, pid=p.id, archive={"text": "demo"})
        with patch.object(channels, "connected", return_value=True):
            views = [
                home(db, u, "Test"),
                greeting(db, "/start message1"),
                account(db, u, "refs", [], None, "testbot"),
                buy(db, u, "card", [p.id, 0], None),
                buy(db, u, "quantity", [p.id, 0, 1], None),
                deposits(db, u, "deposit", [], None),
                systems(db, u, "asystems", [], None),
            ]
        for v in views:
            self.assertIn("<tg-emoji ", render(v.text))

            def keyboard(premium):
                if v.reply:
                    return reply_keyboard({}, premium).keyboard
                return inline_keyboard(screen(v), {}, premium).inline_keyboard

            for row, plain in zip(keyboard(True), keyboard(False), strict=True):
                for b, f in zip(row, plain, strict=True):
                    self.assertIn(b.icon_custom_emoji_id, PREMIUM.values())
                    self.assertTrue(b.text.strip())
                    self.assertIsNone(f.icon_custom_emoji_id)
                    self.assertEqual(
                        getattr(b, "callback_data", None),
                        getattr(f, "callback_data", None),
                    )
        kb = inline_keyboard(screen(views[0]), {"cart": "1234567890123456789"})
        self.assertEqual(
            kb.inline_keyboard[0][0].icon_custom_emoji_id, "1234567890123456789"
        )


class FallbackTests(IsolatedAsyncioTestCase):
    async def test_edit_retries_without_custom_icons(self):
        bot = AsyncMock()
        bot.edit_message_text.side_effect = [
            TelegramBadRequest(method=None, message="invalid emoji"),
            True,
        ]
        view = View(text="💳 50 ₽").btn(
            "💳 Оплатить 50 ₽", "url", "https://t.me/test", icon="pay"
        )
        await panels.show_panel(
            SimpleNamespace(bot=bot, chat=SimpleNamespace(id=1)), 1, screen(view), {}, 2
        )
        first, last = bot.edit_message_text.await_args_list
        self.assertIn("<tg-emoji", first.kwargs["text"])
        self.assertEqual(last.kwargs["text"], view.text)
        b = last.kwargs["reply_markup"].inline_keyboard[0][0]
        self.assertEqual(b.text, "💳 Оплатить 50 ₽")
        self.assertEqual(b.url, "https://t.me/test")
        self.assertIsNone(b.icon_custom_emoji_id)
        bot.send_message.assert_not_awaited()

    async def test_notification_retries_and_keeps_resume_action(self):
        bot = AsyncMock()
        bot.send_message.side_effect = [
            TelegramBadRequest(method=None, message="invalid emoji"),
            SimpleNamespace(message_id=7),
        ]
        with patch.object(panels, "remember"):
            await panels.notice(
                bot, 1, "✅ Оплачено", lambda premium: resume_keyboard(3, {}, premium)
            )
        first, last = bot.send_message.await_args_list
        self.assertIn("<tg-emoji", first.args[1])
        self.assertEqual(last.args[1], "✅ Оплачено")
        for call, custom in [(first, True), (last, False)]:
            b = call.kwargs["reply_markup"].inline_keyboard[0][0]
            self.assertEqual(bool(b.icon_custom_emoji_id), custom)
            self.assertEqual(b.callback_data, "resume:3")
