from asyncio import Lock
from weakref import WeakValueDictionary

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery
from redis.asyncio import Redis


class SerializeChat(BaseMiddleware):
    def __init__(self, redis: Redis | None):
        self.redis = redis
        self.locks = WeakValueDictionary()

    async def __call__(self, handler, event, data):
        msg = event.message if isinstance(event, CallbackQuery) else event
        if not msg or msg.chat.type != "private":
            return
        uid = event.from_user.id
        lock = (
            self.redis.lock(f"store:chat:{uid}", timeout=90, blocking_timeout=60)
            if self.redis
            else self.locks.setdefault(uid, Lock())
        )
        async with lock:
            return await handler(event, data)
