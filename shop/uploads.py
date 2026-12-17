"""Validate the ZIP directory without extracting or running any content."""

from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from aiogram.exceptions import TelegramAPIError


async def archive(msg):
    doc = msg.document
    name = doc.file_name or ""
    if not name.lower().endswith(".zip") or (doc.file_size or 0) > 20 * 1024 * 1024:
        raise ValueError
    try:
        stream = await msg.bot.download(doc)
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
                    or i.flag_bits & 1
                    or (i.external_attr >> 16) & 0o170000 == 0o120000
                ):
                    raise ValueError
    except (TelegramAPIError, BadZipFile, NotImplementedError, OSError) as exc:
        raise ValueError from exc
    return dict(name=name[:180], file_id=doc.file_id, message=msg.message_id)
