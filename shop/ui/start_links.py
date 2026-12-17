"""Public /start templates. A link only displays text and never authorizes a purchase."""

import re

from .base import View, e
from .locale_ru import tr


def formatted(text):
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(text), flags=re.S)


def greeting(db, message):
    code = message.partition(" ")[2].strip()
    body = db.cfg["start_links"].get(code)
    if body:
        return View(text=formatted(body), reply=True, plain_emoji=True)


def valid_code(code):
    return bool(re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", code)) and not code.startswith(
        "ref_"
    )


def manage_links(db, key, args, text, bot):
    links = db.cfg["start_links"]
    v = View()
    root = ["alinks", 0]
    if key == "alinks":
        v.block(tr("Стартовые сообщения")).note(
            tr(
                "Каждая ссылка открывает своё сообщение и нижнее меню. Ссылку может открыть любой пользователь."
            )
        )
        v.btn(tr("Добавить сообщение"), "alinknew", icon="plus")
        return v.paginate(
            list(links),
            args[0],
            ["alinks"],
            lambda code: v.btn(code, "alink", code, args[0], icon="edit"),
        ).back("asettings")
    if key == "alinknew":
        if text is None or not valid_code(text) or text in links:
            v.block(tr("Новая ссылка"))
            if text is not None:
                v.note(tr("Этот код занят или не подходит. Выберите другой."))
            return v.ask(
                tr(
                    "Введите код, например <code>message2</code>. До 64 символов: латинские буквы, цифры, дефис и подчёркивание. Начало <code>ref_</code> занято."
                ),
                [key],
                root,
                ["asettings"],
            )
        return manage_links(db, "alinkedit", [text, 0, None], None, bot)
    code, i, *rest = args
    old = links.get(code)
    back = ["alinks", i]
    url = f"https://t.me/{bot}?start={code}"
    if key == "alink":
        if old is None:
            return v.block(tr("Сообщение удалено")).back(*back)
        v.plain_emoji = True
        return (
            v.block(tr("Стартовое сообщение"), Код=code)
            .note(url)
            .note(formatted(old))
            .btn(tr("Редактировать"), "alinkedit", code, i, old, icon="edit")
            .btn(tr("Удалить"), "alinkdelete", code, i, icon="delete")
            .back(*back)
        )
    if key == "alinkedit":
        if old != rest[0]:
            return v.block(tr("Сообщение изменилось. Откройте его заново.")).back(*back)
        if text is None or not text.strip() or len(text) > 3000:
            v.block(tr("Текст сообщения"), Код=code)
            if old:
                v.note(f"<code>{e(old)}</code>")
            return v.ask(
                tr(
                    "Отправьте текст до 3 000 символов. Для жирного начертания используйте <code>**текст**</code>."
                ),
                [key, *args],
                ["alink", code, i] if old else ["alinknew"],
                root,
            )
        v.plain_emoji = True
        v.block(tr("Предпросмотр")).note(url).note(formatted(text))
        return v.btn(
            tr("Сохранить"),
            "aapply",
            ["start_link", code, text],
            ["alink", code, i],
            tr("Сохранение сообщения"),
            icon="confirm",
        ).back(key, *args, cancel=root)
    if key == "alinkdelete" and old:
        return (
            v.block(tr("Удалить сообщение?"), Код=code)
            .note(tr("Ссылка будет открывать обычное приветствие."))
            .btn(
                tr("Удалить"),
                "aapply",
                ["start_link", code, None],
                back,
                tr("Удаление сообщения"),
                icon="delete",
            )
            .back("alink", code, i, cancel=root)
        )
    raise ValueError
