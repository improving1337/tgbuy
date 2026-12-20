from ..catalog import catalog, page, units
from ..loyalty import completed, spent, tier
from ..models import Order, Product, Unit
from ..orders import checkout_funds, complete, draft
from .base import View, b, date, e, number, on, pct, rub
from .locale_ru import tr
from .texts import SORT, STATUS


def receipt(v, o):
    title = tr("Заказ #{0}", o.id) + (tr(" оформлен") if o.status == "done" else "")
    v.block(
        title,
        Товар=o.name,
        Цена_за_единицу=rub(o.price),
        Количество=tr("{0} шт.", o.qty),
        Стоимость=rub(o.price * o.qty),
        Скидка=f"{o.label} · {rub(o.discount)}",
        Итого=rub(o.amount),
        Дата=date(o.finished or o.date),
        Статус=tr("Ошибка оформления") if o.status == "error" else STATUS[o.status],
    )
    return v


def history(db, u, i, admin=False):
    orders = [o for o in reversed(list(db.all(Order))) if o.uid == u.id]
    done = completed(db, u)
    v = View().block(
        tr("История покупок"),
        Всего_заказов=len(orders),
        Куплено=tr("{0} шт.", sum(o.qty for o in done)),
        Общая_сумма=rub(spent(db, u)),
    )
    route = ["auserorders", u.id] if admin else ["history"]
    v.paginate(
        orders,
        i,
        route,
        lambda o: v.btn(
            f"#{o.id} · {o.name} · {rub(o.amount)}",
            *(["aorder", o.id, route + [i]] if admin else ["detail", o.id, i]),
        ),
    )
    return (
        v.btn(tr("К пользователю"), "auser", u.id, icon="back")
        if admin
        else v.btn(tr("В профиль"), "profile", icon="back")
    )


def buy(db, u, key, args, text):
    f = u.filters
    v = View()
    if key == "catalog":
        items, stock = catalog(db, f)
        i = page(items, args[0] if args else 0)[1]
        v.block(
            tr("Каталог товаров"),
            Доступно_позиций=len(items),
            Всего_товаров=sum(stock[p.id] for p in items),
            Сортировка=SORT[f.get("sort", 0)],
        )
        if not any(p.status == "visible" for p in db.all(Product)):
            return v.note(tr("Каталог пока пуст.")).row(
                b(tr("Назад"), "catalog", 0, icon="back"),
                b(tr("Обновить"), "catalog", 0, icon="refresh"),
                b(tr("Вперёд"), "catalog", 0, icon="forward"),
            )
        v.btn(tr("Настройки отображения"), "filters", icon="settings")
        if not items:
            v.note(tr("Измените фильтры или загляните позже."))
        return v.paginate(
            items,
            i,
            ["catalog"],
            lambda p: v.btn(
                tr("({0} шт.) {1} — {2}", stock[p.id], p.name, rub(p.price)),
                "card",
                p.id,
                i,
                icon="product_row",
            ),
        )
    if key == "filter":
        k, val = args
        f = dict(f)
        if val is None:
            f.pop(k, None)
        else:
            f[k] = val
        u.filters = f
        key = "filters"
    if key == "limit":
        k = args[0]
        if text is not None:
            n = number(text, 0)
            if (
                k == "min"
                and n > f.get("max", 10**6)
                or (k == "max" and n < f.get("min", 0))
            ):
                raise ValueError
            f = u.filters = {**f, k: n}
            key = "filters"
        else:
            return (
                v.block(
                    tr("Минимальная цена") if k == "min" else tr("Максимальная цена")
                )
                .btn(tr("Сбросить значение"), "filter", k, None)
                .ask(
                    tr("Введите цену в рублях от 0 до 1 000 000."),
                    ["limit", k],
                    ["filters"],
                    ["catalog"],
                )
            )
    if key == "reset":
        f = u.filters = {}
        key = "filters"
    if key == "filters":
        low, high = [rub(f[k]) if k in f else tr("Не указана") for k in ("min", "max")]
        stock = f.get("stock", True)
        v.block(
            tr("Настройки каталога"),
            Цена_от=low,
            Цена_до=high,
            Только_в_наличии=on(stock),
            Сортировка=SORT[f.get("sort", 0)],
        )
        return (
            v.btn(tr("Цена от: ") + low, "limit", "min", icon="tag")
            .btn(tr("Цена до: ") + high, "limit", "max", icon="tag")
            .btn(tr("Только в наличии: ") + on(stock), "filter", "stock", not stock)
            .btn(tr("Сортировка"), "sort", icon="settings")
            .row(
                b(tr("Обновить"), "filters", icon="refresh"),
                b(tr("Сбросить настройки"), "reset", icon="cancel"),
            )
            .back("catalog")
        )
    if key == "sort":
        v.block(tr("Сортировка"))
        for i, label in enumerate(SORT):
            v.btn(
                label,
                "filter",
                "sort",
                i,
                icon="confirm" if i == f.get("sort", 0) else "item",
            )
        return v.back("filters", cancel=["catalog"])
    if key == "history":
        return history(db, u, args[0] if args else 0)
    if key in ("detail", "download", "confirm", "cancelorder", "change"):
        oid, i = args
        o = db[Order][oid]
        if o.uid != u.id:
            raise ValueError
        if key in ("detail", "download"):
            if o.status == "done" and any(
                x.delivery == o.id and x.archive for x in db.all(Unit)
            ):
                v.btn(tr("Получить товар"), "download", o.id, i, icon="item")
                if key == "download":
                    v.request = ["documents", o.id, None]
            return (
                receipt(v, o)
                .btn(tr("Поддержка"), "compose", 0, o.id, icon="support")
                .back("history", i)
            )
        if key == "confirm":
            old = tier(db, u)[0]
            pending = o.status == "pending"
            complete(db, u, o)
            if pending and o.status == "done":
                v.request = ["documents", o.id, db[Product][o.pid].after_purchase]
            new = tier(db, u)[0]
            receipt(v, o)
            if new[1] > old[1]:
                v.block(
                    tr("Ваш уровень повышен!"),
                    Уровень=old[0] + " → " + new[0],
                    Предыдущая_скидка=pct(old[2]),
                    Новая_скидка=pct(new[2]),
                )
            return v.btn(tr("История покупок"), "history", icon="history").back(
                "catalog", i
            )
        if o.status == "pending":
            o.status = "cancel"
        if key == "cancelorder":
            return receipt(v, o).back("catalog", i)
        key, args = ("quantity", [o.pid, i])
    pid, i, *rest = args
    p = db[Product][pid]
    n = len(units(db, p))
    if p.status != "visible":
        return v.block(tr("Товар больше не доступен")).back("catalog", i)
    if key == "card":
        sold = sum(o.qty for o in completed(db) if o.pid == p.id)
        v.block(
            p.name,
            Цена=rub(p.price),
            В_наличии=tr("{0} шт.", n),
            Формат=p.format,
            Продано=tr("{0} шт.", sold),
        )
        if p.description:
            v.block(tr("Описание")).note(e(p.description))
        if n:
            v.btn(tr("Купить товар"), "quantity", pid, i, icon="cart")
        else:
            v.note(STATUS["sold"])
        return v.btn(tr("Назад в каталог"), "catalog", i, icon="back")
    if not rest and text is None:
        v.block(
            tr("Оформление заказа"),
            Товар=p.name,
            Цена_за_единицу=rub(p.price),
            Доступно=tr("{0} шт.", n),
        )
        if not n:
            return v.note(STATUS["sold"]).back("catalog", i)
        options = [x for x in (1, 2, 5, 10) if x < n] + [n]
        width = 3 if len(options) == 5 else 4
        for start in range(0, len(options), width):
            group = options[start : start + width]
            v.row(*(b(tr("{0} шт.", x), "quantity", pid, i, x) for x in group))
        return v.ask(
            tr("Введите количество или выберите вариант."),
            ["quantity", pid, i],
            ["card", pid, i],
            ["catalog", i],
        )
    o = draft(db, u, p, number(rest[0] if rest else text))
    if o.status != "pending":
        receipt(v, o)
        if o.status == "short":
            v.btn(tr("Пополнить баланс"), "deposit", icon="wallet")
    else:
        v.block(
            tr("Подтверждение заказа"),
            Товар=p.name,
            Количество=o.qty,
            Стоимость=rub(o.qty * p.price),
            Скидка=f"{o.label} · {rub(o.discount)}",
            Итоговая_стоимость=rub(o.amount),
        ).block(
            tr("Баланс"),
            Доступно=rub(checkout_funds(db, u)),
            После_покупки=rub(checkout_funds(db, u) - o.amount),
        )
        v.btn(tr("Подтвердить покупку"), "confirm", o.id, i, icon="confirm")
    return v.btn(tr("Изменить количество"), "change", o.id, i, icon="back").btn(
        tr("Отменить"), "cancelorder", o.id, i, icon="cancel"
    )
