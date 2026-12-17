import os
import uuid

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Update
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shop import db
from shop.deposits import balance
from shop.main import dispatcher, settings
from shop.models import Base, Order, Unit, User
from shop.seed import seed
from shop.xrocket import api


class FakeTelegram(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.fail_edit = False

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if getattr(
            method, "reply_markup", None
        ) and "icon_custom_emoji_id" in method.reply_markup.model_dump_json(
            exclude_none=True
        ):
            raise TelegramBadRequest(method=method, message="icon unavailable")
        if self.fail_edit and method.__api_method__ == "editMessageText":
            raise TelegramBadRequest(method=method, message="cannot edit")
        return True

    async def close(self):
        pass

    async def stream_content(self, *args, **kwargs):
        yield b""


@pytest.mark.skipif(
    os.getenv("INTEGRATION") != "1", reason="Requires running PostgreSQL and Redis"
)
@pytest.mark.asyncio
async def test_dispatcher(monkeypatch):
    schema = "test_" + uuid.uuid4().hex
    engine = create_async_engine(
        settings.database_url, connect_args={"server_settings": {"search_path": schema}}
    )
    monkeypatch.setattr(
        db, "sessions", async_sessionmaker(engine, expire_on_commit=False)
    )
    monkeypatch.setattr(settings, "admin_ids", {777})
    redis = Redis.from_url(settings.redis_url)
    fake = FakeTelegram()
    bot = Bot("123456:fake-test-token", session=fake)
    dp = dispatcher(redis)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("create schema " + schema))
            await conn.run_sync(Base.metadata.create_all)
        async with db.transaction() as s:
            seed(s)
            s[db.Config][1].values = {**s.cfg, "icons": {"cart": "unavailable"}}
        user = dict(id=777, is_bot=False, first_name="Demo", username="example")
        msg = {
            "from": user,
            "chat": {"id": 777, "type": "private"},
            "date": 1780000000,
            "message_id": 1,
        }
        serial = 0

        async def send(message=None, callback=None):
            nonlocal serial
            serial += 1
            payload = (
                dict(message={**msg, "text": message})
                if message
                else dict(
                    callback_query={
                        "id": str(serial),
                        "from": user,
                        "message": msg,
                        "data": callback,
                        "chat_instance": "1",
                    }
                )
            )
            await dp.feed_update(
                bot, Update(update_id=serial, **payload), bot_name="DemoBot"
            )
            return fake.calls[-1]

        async def click(i=0, j=0):
            return await send(
                callback=fake.calls[-1].reply_markup.inline_keyboard[i][j].callback_data
            )

        assert "Добро" in (await send("/start")).text
        assert len(fake.calls) == 2
        await send("Купить товары")
        assert "Premium Design Pack" in (await click(1)).text
        assert "Оформление" in (await click()).text
        await click(0, 1)
        cb = fake.calls[-1].reply_markup.inline_keyboard[0][0].callback_data
        assert "оформлен" in (await send(callback=cb)).text
        assert "устарела" in (await send(callback=cb)).text
        async with db.transaction() as s:
            assert s[User][777].cash == 800 and s[Order][11].status == "done"
            assert sum(x.delivery == 11 for x in s.all(Unit)) == 3
        await send("Реферальная программа")
        await click()
        assert "Статистика" in (await click()).text
        async with db.transaction() as s:
            assert s[User][777].ref >= 100
        await send("Профиль")
        methods = await click()
        assert methods.reply_markup.inline_keyboard[0][0].text == "xRocket Pay [1,5%]"
        assert "через xRocket Pay" in (await click()).text
        assert "1 015 ₽" in (await click(1)).text
        await click()
        payment_callback = (
            fake.calls[-1].reply_markup.inline_keyboard[0][0].callback_data
        )
        assert "Оплачен" in (await send(callback=payment_callback)).text
        assert "устарела" in (await send(callback=payment_callback)).text
        async with db.transaction() as s:
            assert s[User][777].cash == 1800
        monkeypatch.setattr(settings, "xrocket_token", SecretStr("fake"))
        remote = {}

        async def mock_pay(method, path, **kwargs):
            if method == "POST":
                remote.update(
                    kwargs["json"],
                    id="p1",
                    status="active",
                    links={"telegramBotLink": "https://t.me/xRocket?start=inv_demo"},
                )
            elif method == "GET":
                assert kwargs["params"]["clientInvoiceId"] == remote["clientInvoiceId"]
                remote["status"] = "paid"
            return remote

        monkeypatch.setattr(api, "request", mock_pay)
        await send("Профиль")
        assert "USDT" in (await click()).text
        await click()
        await click()
        new_bill = await click()
        assert new_bill.reply_markup.inline_keyboard[0][0].url.endswith("inv_demo")
        async with db.transaction() as s:
            s[db.RocketInvoice][1].checked_at = None
        assert "Зачислено" in (await click(1)).text
        async with db.transaction() as s:
            assert balance(s, s[User][777]) == 500 and s[User][777].cash == 1800
        await send("/admin")
        await click(3, 0)
        assert "5,00 USDT" in (await click()).text
        assert "p1" in (await click()).text
        await send("/admin")
        fake.fail_edit = True
        stats = await click()
        assert stats.__api_method__ == "sendMessage" and "Статистика" in stats.text
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("drop schema " + schema + " cascade"))
        await engine.dispose()
        await redis.aclose()
