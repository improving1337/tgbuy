from ..models import Order, Ticket, now
from .base import View, b, date, e
from .locale_ru import tr
from .projects import projects
from .texts import CATEGORIES, DEFAULTS, PAGES, STATUS


def thread(db, u, tid, i=0, admin=False):
    t = db[Ticket][tid]
    if not admin and t.uid != u.id:
        raise ValueError
    route = ["athread" if admin else "thread", tid]
    v = View().block(
        tr("Обращение #{0}", tid),
        Категория=t.category,
        **{tr("Заказ"): f"#{t.oid}"} if t.oid else {},
        Создано=date(t.date),
        Статус=STATUS[t.status],
    )
    v.paginate(
        list(reversed(t.replies)),
        i,
        route,
        lambda r: v.note(f"<b>{e(r[0])} · {r[1]}</b>\n{e(r[2])}"),
        3,
    )
    if t.status != "closed":
        v.btn(
            tr("Написать сообщение"),
            "areply" if admin else "reply",
            tid,
            icon="support",
        )
        if admin:
            for k in ("processing", "resolved", "closed"):
                v.btn(STATUS[k], "areason", ["ticket", tid, k], route)
        else:
            v.btn(tr("Закрыть обращение"), "close", tid, icon="cancel")
    return v.btn(tr("К обращениям"), "atickets" if admin else "tickets", 0, icon="back")


def respond(db, u, tid, text, admin=False):
    t = db[Ticket][tid]
    if t.status == "closed" or (not admin and t.uid != u.id):
        raise ValueError
    if text is None:
        return (
            View()
            .block(tr("Ответ в обращении #{0}", tid))
            .ask(
                tr("Введите сообщение до 600 символов."),
                ["areply" if admin else "reply", tid],
                ["athread" if admin else "thread", tid],
                ["atickets" if admin else "tickets", 0],
            )
        )
    if len(text) > 600:
        raise ValueError
    t.replies = [
        *t.replies,
        [tr("Поддержка") if admin else tr("Покупатель"), date(now()), text],
    ]
    t.status = "reply" if admin else "open"
    view = thread(db, u, tid, admin=admin)
    if not admin:
        view.request = ["support", tid, None]
    return view


def support_notice(t, buyer):
    title = (
        tr("Новое обращение #{0}", t.id)
        if len(t.replies) == 1
        else tr("Новый ответ в обращении #{0}", t.id)
    )
    return (
        View()
        .block(
            title,
            Покупатель=buyer.name,
            Telegram_ID=buyer.id,
            Категория=t.category,
            **({"Заказ": f"#{t.oid}"} if t.oid else {}),
        )
        .note(e(t.replies[-1][2]))
        .text
    )


def community(db, u, key, args, text):
    v = View()
    if key in ("services", "projects"):
        return projects(db, key, args)
    if key in ("info", "news"):
        v.block(tr("Информация")).note(
            tr("Здесь собраны инструкции, правила магазина и ответы на частые вопросы.")
        )
        links = [
            b(label, "page", k, icon="support" if k == "faq" else "info")
            for k, (label, _) in PAGES.items()
        ]
        v.row(*links[:2]).row(*links[2:4]).row(links[4]).row(links[5])
        v.btn(tr("Наши проекты"), "projects", 0, icon="services")
        news = db.cfg.get("news") or DEFAULTS["news"]
        return (
            v.btn(tr("Канал с новостями"), "url", news, icon="news")
            .btn(tr("Связаться с поддержкой"), "help", icon="support")
            .back("home")
        )
    if key == "page":
        return v.block(PAGES[args[0]][0]).note(e(db.cfg[args[0]])).back("info")
    if key == "help":
        v.block(tr("Поддержка")).note(e(db.cfg["contact"]))
        for i, label in enumerate(CATEGORIES):
            v.btn(label, "compose", i, 0, icon="support")
        return v.btn(tr("Мои обращения"), "tickets", 0, icon="history").back("info")
    if key == "tickets":
        rows = [t for t in reversed(list(db.all(Ticket))) if t.uid == u.id]
        return (
            v.block(tr("Мои обращения"))
            .paginate(
                rows,
                args[0],
                ["tickets"],
                lambda t: v.btn(
                    f"#{t.id} · {t.category} · {STATUS[t.status]}", "thread", t.id
                ),
            )
            .btn(tr("К поддержке"), "help", icon="back")
        )
    if key == "compose":
        cat, oid = args
        if oid and db[Order][oid].uid != u.id:
            raise ValueError
        if text is None:
            return v.block(CATEGORIES[cat]).ask(
                tr(
                    "Опишите вопрос до 600 символов. Не отправляйте реквизиты и секретные данные."
                ),
                ["compose", cat, oid],
                ["help"],
                ["profile"],
            )
        if len(text) > 600:
            raise ValueError
        t = db.add(Ticket, uid=u.id, category=CATEGORIES[cat], oid=oid)
        return respond(db, u, t.id, text)
    if key == "thread":
        return thread(db, u, *args)
    if key == "reply":
        return respond(db, u, args[0], text)
    if key == "close":
        t = db[Ticket][args[0]]
        if t.uid != u.id:
            raise ValueError
        t.status = "closed"
        return thread(db, u, t.id)
    raise ValueError
