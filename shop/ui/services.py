from .base import View, e, rub
from .locale_ru import tr

SERVICES = {"telegram_login": tr("Вход в аккаунт")}


def services(db, user, key):
    view = View()
    if key == "services":
        view.note(
            tr(
                "⚙️ <b>{0} — Сервисы</b>\n├ Доступно сервисов: {1}\n└ Баланс: <b>{2}</b>",
                e(db.cfg["title"]),
                len(SERVICES),
                rub(user.total),
            )
        )
        view.note(tr("Выберите необходимый сервис:"))
        for route, label in SERVICES.items():
            view.btn(label, route, icon="user")
        return view.btn(tr("В меню"), "home", icon="home")
    if key == "telegram_login":
        return (
            view.block(SERVICES[key])
            .note(
                tr(
                    "Войдите в свой аккаунт на официальном сайте Telegram. Не отправляйте боту файлы сессий, коды входа или пароли."
                )
            )
            .btn(
                tr("Открыть Telegram Web"),
                "url",
                "https://web.telegram.org/",
                icon="forward",
            )
            .back("services", cancel=["home"])
        )
    raise ValueError
