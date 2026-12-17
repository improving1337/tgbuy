from ..loyalty import completed
from ..models import Order, Review, Ticket, User, now
from .base import View, b, date, e
from .locale_ru import tr
from .texts import CATEGORIES, PAGES, STATUS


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
    return thread(db, u, tid, admin=admin)


def review(v, db, r):
    o = db[Order][r.oid]
    return v.block(
        tr("Отзыв #{0}", r.id),
        Покупатель=db[User][o.uid].name,
        Товар=o.name,
        Дата=date(r.date),
    ).note("★" * r.rating + "☆" * (5 - r.rating) + "\n" + e(r.body))


def community(db, u, key, args, text):
    v = View()
    if key == "info":
        v.block(tr("Информация")).note(
            tr(
                "Демонстрационные материалы. Правила и политика не являются готовыми юридическими документами."
            )
        )
        links = [b(label, "page", k, icon="info") for k, (label, _) in PAGES.items()]
        v.row(*links[:2]).row(*links[2:4]).row(links[4]).row(links[5])
        news = db.cfg["news"]
        return v.btn(
            tr("Канал с новостями"), *(["url", news] if news else ["news"]), icon="info"
        ).btn(tr("Связаться с поддержкой"), "help", icon="support")
    if key == "news":
        return v.block(tr("Канал пока не подключён")).back("info")
    if key == "page":
        return (
            v.block(PAGES[args[0]][0])
            .note(e(db.cfg[args[0]]))
            .note(tr("Демонстрационный материал."))
            .back("info")
        )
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
    if key == "reviews":
        rows = [
            r
            for r in reversed(list(db.all(Review)))
            if r.status == "approved"
            and db[Order][r.oid].status == "done"
            and db[Order][r.oid].uid > 0
        ]
        n = len(rows)
        avg = (
            f"{sum(r.rating for r in rows) / n:.1f}".replace(".", ",") + " / 5"
            if n
            else "—"
        )
        pos = f"{sum(r.rating >= 4 for r in rows) * 100 / n:.0f}%" if n else "—"
        v.block(
            tr("Отзывы покупателей"),
            Средняя_оценка=avg,
            Всего_отзывов=n,
            Положительных=pos,
        ).btn(tr("Оставить отзыв"), "write", 0, icon="star")
        return v.paginate(
            rows, args[0] if args else 0, ["reviews"], lambda r: review(v, db, r), 1
        ).back("profile")
    used = {r.oid for r in db.all(Review)}
    available = [o for o in completed(db, u) if o.id not in used]
    if key == "write":
        v.block(tr("Выберите завершённый заказ"))
        if not available:
            v.note(tr("Для отзыва нужен завершённый заказ без отзыва."))
        return v.paginate(
            available,
            args[0],
            ["write"],
            lambda o: v.btn(f"#{o.id} · {o.name}", "rate", o.id),
        ).back("reviews", cancel=["profile"])
    oid = args[0]
    if not any(o.id == oid for o in available):
        raise ValueError
    if key == "rate":
        return (
            v.block(tr("Ваша оценка"))
            .row(*(b(str(n), "review", oid, n, icon="star") for n in range(1, 6)))
            .back("write", 0, cancel=["reviews"])
        )
    if text is None:
        return v.block(tr("Ваш отзыв")).ask(
            tr(
                "Напишите до 600 символов. После модерации текст и никнейм будут видны другим покупателям."
            ),
            ["review", *args],
            ["rate", oid],
            ["reviews"],
        )
    if len(text) > 600:
        raise ValueError
    db.add(Review, oid=oid, rating=args[1], body=text)
    return v.block(tr("Отзыв отправлен на модерацию")).back("reviews")
