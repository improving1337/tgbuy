from datetime import datetime, timedelta

from ..loyalty import completed
from ..models import Entry, Payment, Product, Unit, User, now
from .base import View, b, rub
from .locale_ru import tr

PERIODS = [tr("Сегодня"), tr("Вчера"), tr("7 дней"), tr("30 дней"), tr("Всё время")]


def report(db, index=0, dashboard=False):
    today = now().replace(hour=0, minute=0, second=0, microsecond=0)
    start = [
        today,
        today - timedelta(days=1),
        today - timedelta(days=6),
        today - timedelta(days=29),
        datetime.min,
    ][index]
    end = today if index == 1 else today + timedelta(days=1)
    users = [u for u in db.all(User) if u.id > 0]
    sales = [o for o in completed(db) if start <= o.finished < end]
    total = sum(o.amount for o in sales)
    active = {p.id for p in db.all(Product) if p.status != "archive"}
    stock = [
        x
        for x in db.all(Unit)
        if x.pid in active and x.archive and not x.delivery and not x.retired
    ]
    v = View()
    if dashboard:
        return (
            v.block(
                tr("Панель управления"),
                Пользователей=len(users),
                Заказов_сегодня=len(sales),
                Оборот_сегодня=rub(total),
                Товаров_в_наличии=tr("{0} шт.", len(stock)),
            )
            .btn(tr("Статистика"), "astats", 0, icon="stats")
            .row(
                b(tr("Товары"), "aproducts", 0, icon="cart"),
                b(tr("Добавить товары"), "abatch", icon="plus"),
            )
            .row(
                b(tr("Пользователи"), "ausers", 0, icon="user"),
                b(tr("Заказы"), "aorders", 0, icon="history"),
            )
            .row(
                b(tr("Финансы"), "afinance", 0, icon="wallet"),
                b(tr("Заявки на вывод"), "apayments", 0, icon="withdraw"),
            )
            .row(
                b(tr("Промокоды"), "apromos", 0, icon="percent"),
                b(tr("Отзывы"), "areviews", 0, icon="star"),
            )
            .row(
                b(tr("Обращения"), "atickets", 0, icon="support"),
                b(tr("Информация"), "ainfo", icon="info"),
            )
            .btn(tr("Настройки"), "asettings", icon="settings")
            .btn(tr("Вернуться в магазин"), "home", icon="back")
        )
    v.block(tr("Статистика · ") + PERIODS[index]).block(
        tr("Пользователи"),
        Всего=len(users),
        Новых=sum(start <= u.date < end for u in users),
        Активных=sum(
            any(
                start.date().isoformat() <= d < end.date().isoformat() for d in u.visits
            )
            for u in users
        ),
    )
    v.block(
        tr("Продажи"),
        Заказов=len(sales),
        Продано_товаров=sum(o.qty for o in sales),
        Средний_чек=rub(round(total / len(sales)) if sales else 0),
        Оборот=rub(total),
    )
    v.block(
        tr("Финансы"),
        Пополнения=rub(
            sum(
                x.amount
                for x in db.all(Entry)
                if x.id > db.cfg.get("last_demo_entry", 0)
                and x.kind == "deposit"
                and start <= x.date < end
            )
        ),
        Основные_балансы=rub(sum(u.cash for u in users)),
        Реферальные_балансы=rub(sum(u.ref for u in users)),
        Заявок_на_вывод=sum(
            p.kind == "withdraw" and p.reference is not None and start <= p.date < end
            for p in db.all(Payment)
        ),
    )
    ids = {x.pid for x in stock}
    v.block(
        tr("Склад"),
        Позиций=len(active),
        В_наличии=tr("{0} шт.", len(stock)),
        Без_остатка=len(active - ids),
    )
    choices = [b(label, "astats", i, icon="history") for i, label in enumerate(PERIODS)]
    return v.row(*choices[:2]).row(*choices[2:]).back("admin")
