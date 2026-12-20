from ..uploads import text_units
from .base import View, e
from .locale_ru import tr


def collect(pid, name, files, price, options, text, cancel):
    mode = options.get("mode")
    v = View()

    def route(next_mode):
        return ["aunits", pid, name, files, price, {**options, "mode": next_mode}]

    previous = (
        ["aprice", pid, name, files, options]
        if pid
        else ["afield", pid, name, files, price, options, "after_purchase"]
    )
    if not mode:
        return (
            v.block(
                tr("Формат товара · 3 из 4") if pid else tr("Формат товара · 5 из 6"),
                Товар=name,
                Добавлено=len(files),
            )
            .btn(tr("Файл"), *route("file"), icon="item")
            .btn(tr("Текстовый товар"), *route("text"), icon="edit")
            .back(*previous, cancel=cancel)
        )
    if mode == "text":
        return (
            v.block(tr("Текстовый товар"), Товар=name, Добавлено=len(files))
            .note(tr("Как разделять товары?"))
            .btn(tr("Каждый товар с новой строки"), *route("lines"), icon="item")
            .btn(
                tr("Каждый товар отдельным сообщением"), *route("messages"), icon="edit"
            )
            .back(*route(None), cancel=cancel)
        )
    prompts = {
        "file": tr(
            "Отправьте документы по одному или группой. Один файл — один товар. Для ZIP действует лимит 20 МБ."
        ),
        "lines": tr(
            "Отправьте список. Каждая непустая строка станет отдельным товаром."
        ),
        "messages": tr(
            "Отправляйте товары по одному сообщению. Переносы строк внутри сообщения сохранятся."
        ),
    }
    error = None
    if text is not None:
        try:
            if mode == "file":
                if not isinstance(text, list):
                    raise ValueError
                seen = {item.get("message") for item in files}
                added = [item for item in text if item["message"] not in seen]
            else:
                added = text_units(text, mode)
            if len(files) + len(added) > 500:
                error = tr("Партия не изменена. В ней может быть до 500 товаров.")
            else:
                files = [*files, *added]
        except ValueError:
            error = (
                tr("Отправьте товар как документ.")
                if mode == "file"
                else tr(
                    "Сообщение не добавлено. Отправьте текст без учётных данных и кодов доступа."
                )
            )
    v.block(
        tr("Загрузка файлов") if mode == "file" else tr("Текстовые товары"),
        Товар=name,
        Добавлено=len(files),
    )
    if error:
        v.note(e(error))
    if files:
        names = [e(item["name"]) for item in files[-5:] if "name" in item]
        if mode == "file" and names:
            v.note("\n".join(names))
        v.btn(
            tr("Готово"), "apreview", pid, name, files, price, options, icon="confirm"
        )
        v.btn(
            tr("Убрать последний товар"),
            "aunits",
            pid,
            name,
            files[:-1],
            price,
            options,
            icon="delete",
        )
    return v.ask(
        prompts[mode], route(mode), route(None if mode == "file" else "text"), cancel
    )
