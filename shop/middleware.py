from asyncio import Lock, sleep
from weakref import WeakValueDictionary

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery
from redis.asyncio import Redis


class SerializeChat(BaseMiddleware):
    def __init__(self, redis: Redis | None):
        self.redis = redis
        self.locks = WeakValueDictionary()
        self.albums = {}

    async def __call__(self, handler, event, data):
        msg = event.message if isinstance(event, CallbackQuery) else event
        if not msg or msg.chat.type != "private":
            return
        uid = event.from_user.id
        if event is msg and msg.document and msg.media_group_id:
            key = (uid, msg.media_group_id)
            if key in self.albums:
                self.albums[key].append(msg)
                return
            self.albums[key] = [msg]
            try:
                await sleep(0.65)
            finally:
                data["album"] = sorted(self.albums.pop(key), key=lambda x: x.message_id)
        lock = (
            self.redis.lock(f"store:chat:{uid}", timeout=90, blocking_timeout=60)
            if self.redis
            else self.locks.setdefault(uid, Lock())
        )
        async with lock:
            return await handler(event, data)
