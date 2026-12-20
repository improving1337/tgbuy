"""Store Telegram document references or literal text. Never execute products."""

import re
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from aiogram.exceptions import TelegramAPIError

from .ui.locale_ru import tr


def restricted_file(name):
    path = PurePosixPath(name.replace("\\", "/").casefold())
    return "tdata" in path.parts or path.name.endswith(
        (".session", ".session-journal", ".session-wal", ".session-shm")
    )


async def document(msg):
    doc = msg.document
    name = doc.file_name or tr("Файл")
    if restricted_file(name) or not doc.file_id or doc.file_size == 0:
        raise ValueError
    if name.lower().endswith(".zip"):
        if (doc.file_size or 0) > 20 * 1024 * 1024:
            raise ValueError
        await check_zip(msg)
    return dict(name=name[:180], file_id=doc.file_id, message=msg.message_id)


async def check_zip(msg):
    try:
        stream = await msg.bot.download(msg.document)
        with ZipFile(stream) as z:
            entries = z.infolist()
            if not any(not i.is_dir() for i in entries):
                raise ValueError
            for i in entries:
                path = PurePosixPath(i.filename.replace("\\", "/"))
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or ":" in str(path)
                    or restricted_file(i.filename)
                    or i.flag_bits & 1
                    or (i.external_attr >> 16) & 0o170000 == 0o120000
                ):
                    raise ValueError
    except (TelegramAPIError, BadZipFile, NotImplementedError, OSError) as exc:
        raise ValueError from exc


def text_units(body, mode):
    if not isinstance(body, str) or mode not in ("lines", "messages"):
        raise ValueError
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if not lines or any(
        re.fullmatch(r"[^\s:]+\s*:\s*(?!//)\S+", line)
        or re.match(r"(?i)(пароль|password|логин|login|код доступа)\s*[:=]", line)
        for line in lines
    ):
        raise ValueError
    return [{"text": value} for value in (lines if mode == "lines" else [body])]


def product_format(items):
    labels = set()
    for item in items:
        if "text" in item:
            labels.add(tr("Текст"))
        else:
            suffix = PurePosixPath(item.get("name", "file.zip")).suffix[1:].upper()
            labels.add(suffix if re.fullmatch("[A-Z0-9]{1,12}", suffix) else tr("Файл"))
    if len(labels) == 1:
        return labels.pop()
    return tr("Файлы и текст") if tr("Текст") in labels else tr("Файлы")
