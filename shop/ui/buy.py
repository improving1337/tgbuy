from ..catalog import catalog, page, units
from ..loyalty import completed, spent, tier
from ..models import Order, Product, Unit
from ..orders import check, complete, draft, quote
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
    orders = [
        o
        for o in reversed(list(db.all(Order)))
        if o.uid == u.id and (admin or o.status in ("done", "refunded"))
    ]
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


def checkout(db, u, o, i):
    v = View(text="🛒 <b>Оформление покупки</b>")
    v.note(f"📦 {e(o.name)}" + (f" × {o.qty}" if o.qty > 1 else ""))
    if o.status not in ("pending", "short"):
        reason = (
            "Товара не хватает в наличии."
            if o.status == "sold"
            else "Условия заказа изменились."
        )
        return v.note(reason + " Деньги не списаны.").back("catalog", i)
    if o.discount:
        v.note(f"Скидка: {rub(o.discount)}")
    v.note(f"Стоимость: <b>{rub(o.amount)}</b>\nВаш баланс: <b>{rub(u.total)}</b>")
    if o.status == "short":
        missing = o.amount - u.total
        v.note(f"Не хватает <b>{rub(missing)}</b>")
        n = min(max(missing, db.cfg["low"]), db.cfg["high"])
        if n != missing:
            limit = "Минимум" if n > missing else "Максимум за один раз"
            v.note(f"{limit} для пополнения — {rub(n)}.")
        v.btn(f"💳 Пополнить на {rub(n)}", "deposit", o.id, icon="wallet")
    else:
        v.btn(
            f"Подтвердить покупку за {rub(o.amount)}",
            "confirm",
            o.id,
            i,
            icon="confirm",
        )
    return v.btn("← Назад", "card", o.pid, i, icon="back")


def resume(db, u, oid):
    o = db[Order].get(oid)
    if not o or o.uid != u.id or o.status != "short":
        raise ValueError
    p = db[Product][o.pid]
    for field, value in quote(db, u, p, o.qty).items():
        setattr(o, field, value)
    o.status = check(db, u, p, o)
    return checkout(db, u, o, 0)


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
        if not items:
            v.note(
                "Измените фильтры или загляните позже."
                if f
                else "Сейчас нет товаров в наличии."
            )

        def product_row(p):
            label = tr("({0} шт.) {1} — {2}", stock[p.id], p.name, rub(p.price))
            v.btn(label, "card", p.id, i, icon="product_row")

        if len(items) > 10:
            v.paginate(items, i, ["catalog"], product_row)
        else:
            for product in items:
                product_row(product)
        v.btn("Фильтры", "filters", icon="filters")
        v.row(
            b("Профиль", "profile", icon="user"),
            b("Мои покупки", "history", 0, icon="history"),
        )
        return v.row(
            b("В меню", "home", icon="home"), b("Помощь", "help", icon="support")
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
                v.btn(tr("Получить товар"), "download", o.id, i, icon="download")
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
            if not pending or o.status != "done":
                return checkout(db, u, o, i)
            v.request = ["documents", o.id, db[Product][o.pid].after_purchase]
            v.note("✅ <b>Покупка успешна!</b>")
            qty = f" × {o.qty}" if o.qty > 1 else ""
            v.note(
                f"📦 {e(o.name)}{qty}\n💵 Оплачено: <b>{rub(o.amount)}</b>\n🧾 Заказ #{o.id}"
            )
            new = tier(db, u)[0]
            if new[1] > old[1]:
                v.note(f"Ваша скидка выросла до {pct(new[2])}!")
            return (
                v.btn("📦 Получить повторно", "download", o.id, 0, icon="download")
                .btn("🆘 Проблема с заказом", "compose", 0, o.id, icon="support")
                .btn("🛍 Продолжить покупки", "catalog", i, icon="cart")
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
        v.note(f"📦 <b>{e(p.name)}</b>")
        if p.description:
            v.note(e(p.description))
        price = quote(db, u, p, 1)["amount"]
        v.note(f"💵 Цена: <b>{rub(price)}</b>\n📦 В наличии: {n} шт.")
        if n:
            v.text += "\n⚡ Мгновенная выдача после оплаты"
            v.btn(f"🛒 Купить за {rub(price)}", "quantity", pid, i, 1, icon="buy")
        if n > 1:
            v.btn("📦 Купить несколько", "quantity", pid, i, icon="product")
        return v.btn("← В каталог", "catalog", i, icon="back")
    if not rest and text is None:
        v.block(
            tr("Оформление заказа"),
            Товар=p.name,
            Цена_до_скидок=rub(p.price),
            Доступно=tr("{0} шт.", n),
        )
        if not n:
            return v.note(STATUS["sold"]).back("catalog", i)
        options = [x for x in (1, 2, 5, 10) if x < n] + [n]
        width = 3 if len(options) == 5 else 4
        for start in range(0, len(options), width):
            group = options[start : start + width]
            v.row(
                *(
                    b(tr("{0} шт.", x), "quantity", pid, i, x, icon="product")
                    for x in group
                )
            )
        return v.ask(
            tr("Введите количество или выберите вариант."),
            ["quantity", pid, i],
            ["card", pid, i],
            ["catalog", i],
        )
    qty = number(rest[0] if rest else text)
    if qty > n:
        if not n:
            return v.note("⚠️ Товар закончился.").back("catalog", i)
        v.input = ["quantity", pid, i]
        return v.note(f"⚠️ В наличии {n} шт. Введите количество от 1 до {n}.").back(
            "card", pid, i
        )
    return checkout(db, u, draft(db, u, p, qty), i)
