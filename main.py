"""Запуск магазина из корня проекта через python main.py."""

import asyncio
from contextlib import AsyncExitStack, suppress

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.utils.token import TokenValidationError
from redis.asyncio import Redis

from shop import cryptobot
from shop.bot import dispatcher
from shop.config import settings
from shop.db import engine, migrate, transaction
from shop.deposits import poll_deposits
from shop.seed import initialize


async def main():
    if not settings.bot_token:
        raise SystemExit("Укажите BOT_TOKEN в файле .env рядом с main.py.")
    try:
        bot = Bot(
            settings.bot_token.get_secret_value(),
            default=DefaultBotProperties(
                parse_mode="HTML", link_preview_is_disabled=True
            ),
        )
    except TokenValidationError:
        raise SystemExit("Проверьте формат BOT_TOKEN в .env.") from None

    async with AsyncExitStack() as stack:
        stack.push_async_callback(engine.dispose)
        stack.push_async_callback(bot.session.close)
        redis = None
        if settings.redis_url:
            redis = await stack.enter_async_context(Redis.from_url(settings.redis_url))
            await redis.ping()
        await migrate()
        async with transaction() as store:
            initialize(store)
        bot_name = (await bot.me()).username
        poller = (
            asyncio.create_task(poll_deposits(bot))
            if cryptobot.enabled()
            or settings.xrocket_token
            or settings.banka_api_key
            or settings.wallet_address
            else None
        )
        try:
            await dispatcher(redis).start_polling(
                bot, bot_name=bot_name, close_bot_session=False
            )
        finally:
            if poller:
                poller.cancel()
                with suppress(asyncio.CancelledError):
                    await poller


if __name__ == "__main__":
    asyncio.run(main())
