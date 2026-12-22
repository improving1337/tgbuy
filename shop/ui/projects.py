from urllib.parse import urlsplit
from uuid import uuid4

from .base import View, e
from .locale_ru import tr


def project_url(text):
    url = text.strip()
    if url.lower().startswith("t.me/"):
        url = "https://" + url
    if len(url) > 1024 or any(c.isspace() or ord(c) < 32 or c == "\\" for c in url):
        raise ValueError
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or "." not in parsed.hostname
        or parsed.username is not None
        or parsed.port not in (None, 443)
        or (parsed.hostname == "t.me" and not parsed.path.strip("/"))
    ):
        raise ValueError
    return url


def projects(db, key, args, text=None):
    rows = db.cfg.get("projects", [])
    v = View(text=tr("🛠️ <b>Наши проекты</b>"))
    root = ["aprojects", 0]
    if key in ("projects", "services", "aprojects"):
        if key == "services":
            v.text = "🛠️ <b>Наши сервисы</b>"
        admin = key == "aprojects"
        if admin:
            v.btn(tr("Добавить проект"), "aprojectname", None, icon="plus")
        if rows:
            v.note(
                tr("Выберите проект для редактирования.")
                if admin
                else tr("Выберите интересующий вас проект, чтобы открыть:")
            )

            def show(row):
                if admin:
                    v.btn(row["name"], "aproject", row["id"], icon="edit")
                else:
                    v.btn(row["name"], "url", row["url"], icon="product_row")

            if len(rows) > 10:
                v.paginate(rows, args[0], [key], show)
            else:
                for row in rows:
                    show(row)
        else:
            if key != "services":
                v.note(tr("Проектов пока нет."))
        if key == "services":
            v.btn("Профиль", "profile", icon="user")
            v.btn("Помощь", "help", icon="support")
            return v.btn("Информация", "info", icon="info").back("home")
        return v.back("ainfo" if admin else "info")

    pid = args[0]
    old = next((p for p in rows if p["id"] == pid), None)
    if pid and not old:
        return v.note(tr("Проект удалён.")).back(*root)
    back = ["aproject", pid] if pid else root
    if key == "aproject" and old:
        return (
            v.note(f"<b>{e(old['name'])}</b>\n{e(old['url'])}")
            .btn(tr("Открыть проект"), "url", old["url"], icon="forward")
            .btn(tr("Редактировать"), "aprojectname", pid, icon="edit")
            .btn(
                tr("Удалить"),
                "areason",
                ["project", pid, old["name"], None],
                back,
                icon="delete",
            )
            .back(*root)
        )
    if key == "aprojectname":
        if not text or len(text) > 64 or len(text.splitlines()) != 1:
            if text is not None:
                v.note(tr("Укажите название в одну строку до 64 символов."))
            if old:
                v.btn(tr("Оставить название"), "aprojecturl", pid, old["name"])
            return v.ask(tr("Отправьте визуальное название:"), [key, pid], back, root)
        args = [pid, text]
        key, text = "aprojecturl", None
    if key == "aprojecturl":
        name = args[1]
        v.note(f"<b>{e(name)}</b>")
        if text is not None:
            try:
                url = project_url(text)
            except ValueError:
                v.note(
                    tr(
                        "Проверьте ссылку. Подойдёт t.me/autoposter или ссылка с https://."
                    )
                )
            else:
                return (
                    v.note(e(url))
                    .btn(name, "url", url, icon="product_row")
                    .btn(
                        tr("Сохранить"),
                        "aapply",
                        ["project", pid or uuid4().hex, name, url],
                        root,
                        tr("Сохранение проекта"),
                        icon="confirm",
                    )
                    .back(key, *args, cancel=root)
                )
        return v.ask(
            tr("Отправьте ссылку на проект:"), [key, *args], ["aprojectname", pid], root
        )
    raise ValueError
