from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery
from redis.asyncio import Redis


class SerializeChat(BaseMiddleware):
    def __init__(self, redis: Redis):
        self.redis = redis

    async def __call__(self, handler, event, data):
        msg = event.message if isinstance(event, CallbackQuery) else event
        if not msg or msg.chat.type != "private":
            return
        async with self.redis.lock(
            f"store:chat:{event.from_user.id}", timeout=90, blocking_timeout=60
        ):
            return await handler(event, data)
