from urllib.parse import quote

from ..catalog import units
from ..config import settings
from ..deposits import balance, invoices
from ..finance import activate, invoice, reserve, resolve, settle, withdraw
from ..loyalty import completed, earned, invites, spent, tier
from ..models import Activation, Entry, Payment, Product, Promo, User, now
from ..orders import complete, draft
from .base import View, b, date, e, number, pct, rub
from .deposits import mode, usdt
from .locale_ru import tr
from .texts import DEMO, OP, OPS, STATUS, TYPES, WITHDRAW


def progress(v, cur, nxt, n):
    if nxt:
        goal = nxt[1]
        ratio = n * 100 // goal
        v.block(
            tr("Следующий уровень · ") + nxt[0],
            Прогресс=f"{n:,} / {rub(goal)}".replace(",", " "),
            Осталось=rub(goal - n),
        )
        v.note("█" * (ratio // 10) + "░" * (10 - ratio // 10) + f" {ratio}%")


def levels(v, items):
    v.block(tr("Доступные уровни")).note(
        "\n".join(
            (
                tr("{0} — {1} от {2}", name, pct(rate), rub(low))
                for name, low, rate in items
            )
        )
    )
    return v


def operations(db, u, k="all", i=0, admin=False):
    v = View().block(tr("История операций"), Фильтр=OPS[k])
    rows = [
        x
        for x in reversed(list(db.all(Entry)))
        if x.uid == u.id
        and (k in ("all", x.kind) or (k == "withdraw" and x.kind == "release"))
    ]
    route = ["aops", u.id] if admin else ["ops"]
    v.btn(tr("Фильтр"), "afilter" if admin else "opfilter", u.id, icon="settings")

    def line(x):
        sign = "+" if x.amount >= 0 else "−"
        ref = f" #{x.source}" if x.source else ""
        v.note(
            f"<b>{sign}{rub(abs(x.amount))}</b> — {OP[x.kind]}{ref} · {date(x.date)}"
        )

    v.paginate(rows, i, route + [k], line)
    return (
        v.btn(tr("К пользователю"), "auser", u.id, icon="back")
        if admin
        else v.btn(tr("В профиль"), "profile", icon="back")
    )


def opfilter(u, admin=False):
    v = View().block(tr("Фильтр операций"))
    route = ["aops", u.id] if admin else ["ops"]
    for k, label in OPS.items():
        v.btn(label, *route, k)
    return v.back(*route)


def referral_stats(v, db, u):
    cur, nxt = tier(db, u, True)
    n, active = invites(db, u)
    total = earned(db, u)
    held = reserve(db, u)
    v.block(
        tr("Ваш статус"),
        Уровень=cur[0],
        Вознаграждение=pct(cur[2]),
        Приглашено=n,
        Активных_покупателей=active,
    ).block(
        tr("Статистика"),
        Всего_заработано=rub(total),
        Доступно_для_вывода=rub(u.ref),
        В_обработке=rub(held),
        Использовано=rub(total + u.debt - u.ref - held),
    )
    if u.debt:
        v.note(tr("К зачёту после возврата: ") + rub(u.debt))
    progress(v, cur, nxt, total)
    return v


def account(db, u, key, args, text, bot):
    v = View()
    c = db.cfg
    cur, nxt = tier(db, u)
    ref = tier(db, u, True)[0]
    if key == "profile":
        v.block(
            tr("Личный кабинет"),
            Никнейм=u.name,
            ID=u.id,
            Дата_регистрации=date(u.date),
            Куплено_товаров=tr("{0} шт.", sum(o.qty for o in completed(db, u))),
        )
        money = dict(
            Общий_баланс=rub(u.total),
            Основной_баланс=rub(u.cash),
            Бонусы=rub(u.bonus),
            Доступно_для_вывода=rub(u.ref),
        )
        if reserve(db, u):
            money[tr("В_резерве")] = rub(reserve(db, u))
        if settings.xrocket_token or invoices(db, u):
            v.block(mode(), Баланс_USDT=usdt(balance(db, u)))
            money_title = tr("Демонстрационные финансы")
        else:
            money_title = tr("Финансы")
        v.block(money_title, **money).block(
            tr("Персональная скидка"),
            Уровень=cur[0],
            Скидка=pct(cur[2]),
            **{tr("До_следующего_уровня"): rub(nxt[1] - spent(db, u))} if nxt else {},
        )
        v.block(
            tr("Реферальная программа"),
            Уровень=ref[0],
            Вознаграждение=pct(ref[2]),
            Приглашено=invites(db, u)[0],
            Всего_заработано=rub(earned(db, u)),
        )
        live = bool(settings.xrocket_token or invoices(db, u))
        v.btn(tr("Пополнить баланс"), "xhome" if live else "deposit", icon="wallet")
        if live:
            v.btn(tr("Пополнить тестовые рубли"), "deposit", icon="wallet")
        return (
            v.btn(tr("Вывести средства"), "withdraw", icon="withdraw")
            .btn(tr("Ввести промокод"), "promo", icon="percent")
            .row(
                b(tr("Персональная скидка"), "discount", icon="tag"),
                b(tr("Реферальная программа"), "refs", icon="group"),
            )
            .row(
                b(tr("История покупок"), "history", icon="history"),
                b(tr("История операций"), "ops", icon="history"),
            )
            .btn(tr("Обновить профиль"), "profile", icon="refresh")
        )
    if key == "discount":
        v.block(
            tr("Персональная скидка"),
            Уровень=cur[0],
            Ваша_скидка=pct(cur[2]),
            Всего_потрачено=rub(spent(db, u)),
            Всего_сэкономлено=rub(sum(o.discount for o in completed(db, u))),
        )
        progress(v, cur, nxt, spent(db, u))
        return (
            levels(v, c["tiers"])
            .note(tr("При покупке применяется самая выгодная скидка."))
            .back("profile")
        )
    demo_id = -100 - u.id
    if key == "simulate":
        if demo_id in db[User]:
            raise ValueError
        match = next(
            (
                (p, (2000 + p.price - 1) // p.price)
                for p in db.all(Product)
                if p.status == "visible" and len(units(db, p)) * p.price >= 2000
            ),
            None,
        )
        if not match:
            return v.block(tr("Недостаточно товаров для тестового заказа")).back("refs")
        p, n = match
        if not args:
            return (
                v.block(
                    tr("Тестовый приглашённый"),
                    Товар=p.name,
                    Количество=n,
                    Сумма=rub(p.price * n),
                )
                .note(
                    tr(
                        "Создадим одного вымышленного покупателя и спишем партию с демосклада. Ваш баланс не расходуется. Доступно один раз."
                    )
                )
                .btn(tr("Подтвердить"), "simulate", p.id, n, p.price, icon="confirm")
                .back("refs", cancel=["profile"])
            )
        if args != [p.id, n, p.price]:
            raise ValueError
        buyer = db.add(
            User, id=demo_id, name="demo_guest", parent=u.id, cash=n * p.price
        )
        complete(db, buyer, draft(db, buyer, p, n))
        key = "refs"
    if key == "refs":
        link = f"https://t.me/{bot}?start=ref_{u.id}"
        v.block(tr("Реферальная программа")).note(
            tr(
                "Приглашайте новых покупателей и получайте процент от покупок с основного баланса."
            )
        )
        referral_stats(v, db, u).block(tr("Ваша реферальная ссылка")).note(link)
        if demo_id not in db[User]:
            v.btn(tr("Смоделировать покупку друга"), "simulate", icon="group")
        return (
            v.btn(
                tr("Поделиться ссылкой"),
                "url",
                "https://t.me/share/url?url=" + quote(link, safe=""),
                icon="group",
            )
            .btn(tr("Реферальные уровни"), "levels", icon="group")
            .btn(tr("История начислений"), "ops", "reward", icon="history")
            .btn(tr("Вывести средства"), "withdraw", icon="withdraw")
            .back("profile")
        )
    if key == "levels":
        return levels(v, c["refs"]).back("refs")
    if key == "ops":
        return operations(db, u, *args)
    if key == "opfilter":
        return opfilter(u)
    if key == "promo":
        if text is None:
            for a in db.all(Activation):
                if a.uid == u.id and (not a.used):
                    promo = db[Promo][a.code]
                    if promo.active and promo.expires > now():
                        v.note(
                            tr(
                                "{0} · {1} · от {2}",
                                e(promo.name),
                                TYPES[promo.kind],
                                rub(promo.minimum),
                            )
                        )
                        if len(v.text) > 1800:
                            break
            return v.block(tr("Промокод")).ask(
                tr("Введите промокод магазина. Например, DEMO100."),
                ["promo"],
                ["profile"],
                ["profile"],
            )
        try:
            p = activate(db, u, text)
        except ValueError:
            return v.block(tr("Промокод недоступен")).ask(
                tr("Проверьте написание, срок действия и лимит активаций."),
                ["promo"],
                ["profile"],
                ["profile"],
            )
        return (
            v.block(
                tr("Промокод активирован"),
                Тип=TYPES[p.kind],
                Размер=f"{p.value}%" if p.kind == "percent" else rub(p.value),
                Минимум_покупки=rub(p.minimum),
            )
            .note(
                tr("Бонус с порогом начисляется после покупки. Скидки не суммируются.")
            )
            .back("profile")
        )
    if key == "deposit":
        v.block(tr("Пополнение баланса"), Текущий_баланс=rub(u.total), Валюта="RUB")
        if settings.xrocket_token:
            v.note(DEMO)
        if c["rocket"]:
            v.note(tr("Выберите способ пополнения.")).btn(
                tr("Симулятор [{0}]", pct(c["fee"]))
                if settings.xrocket_token
                else f"xRocket Pay [{pct(c['fee'])}]",
                "rocket",
                icon="wallet",
            )
        else:
            v.note(tr("Способы пополнения временно недоступны."))
        return v.btn(tr("История счетов"), "bills", "deposit", 0, icon="history").back(
            "profile"
        )
    if key == "rocket":
        if not args and text is None:
            v.block(
                tr("Демонстрационное пополнение")
                if settings.xrocket_token
                else tr("Пополнение через xRocket Pay"),
                Комиссия=pct(c["fee"]),
                Валюта="RUB",
                Минимум=rub(c["low"]),
                Максимум=rub(c["high"]),
            )
            for group in ((100, 250, 500), (1000, 2500, 5000)):
                buttons = [
                    b(rub(n), "rocket", n, icon="wallet")
                    for n in group
                    if c["low"] <= n <= c["high"]
                ]
                if buttons:
                    v.row(*buttons)
            return v.ask(
                tr("Введите сумму в рублях или выберите вариант."),
                ["rocket"],
                ["deposit"],
                ["profile"],
            )
        p = invoice(db, u, number(args[0] if args else text))
        key, args = ("bill", [p.id, "waiting"])
    if key == "bills":
        kind, i = args
        is_w = kind == "withdraw"
        if not is_w:
            for bill in db.all(Payment):
                settle(db, u, bill, "waiting")
        rows = [
            p
            for p in reversed(list(db.all(Payment)))
            if p.uid == u.id and p.kind == kind
        ]
        v.block(tr("Мои заявки") if is_w else tr("История счетов"))
        v.paginate(
            rows,
            i,
            ["bills", kind],
            lambda p: v.btn(
                f"#{p.id} · {rub(p.amount)} · {(WITHDRAW if is_w else STATUS)[p.status]}",
                "request" if is_w else "bill",
                p.id,
                "waiting",
            ),
        )
        return v.btn(tr("В профиль"), "profile", icon="back")
    if key in ("bill", "sim"):
        pid, state = args
        p = db[Payment][pid]
        if p.uid != u.id or p.kind != "deposit":
            raise ValueError
        settle(db, u, p, state)
        v.block(
            tr("Счёт на пополнение #{0}", pid),
            Сумма=rub(p.amount),
            Комиссия=rub(p.fee),
            Итого=rub(p.amount + p.fee),
            Статус=tr("Ошибка оплаты") if p.status == "error" else STATUS[p.status],
        ).note(DEMO)
        if p.status == "waiting":
            if key == "sim":
                return (
                    v.note(tr("Выберите результат симуляции."))
                    .btn(tr("Успешная оплата"), "bill", pid, "paid", icon="confirm")
                    .row(
                        b(tr("Ошибка оплаты"), "bill", pid, "error"),
                        b(tr("Истёк срок"), "bill", pid, "expired"),
                    )
                    .back("bill", pid, "waiting", cancel=["bill", pid, "cancel"])
                )
            v.btn(tr("Перейти к оплате"), "sim", pid, "waiting", icon="wallet").btn(
                tr("Проверить оплату"), "bill", pid, "waiting", icon="refresh"
            ).btn(tr("Отменить счёт"), "bill", pid, "cancel", icon="cancel")
        return v.back("deposit")
    if key == "withdraw":
        if text is None:
            return (
                v.block(
                    tr("Вывод средств"),
                    Доступно_для_вывода=rub(u.ref),
                    Минимум=rub(c["wmin"]),
                    Максимум=rub(c["wmax"]),
                    В_обработке=rub(reserve(db, u)),
                )
                .btn(tr("Мои заявки"), "bills", "withdraw", 0, icon="history")
                .ask(
                    tr("Введите сумму в рублях. Реквизиты не нужны."),
                    ["withdraw"],
                    ["profile"],
                    ["profile"],
                )
            )
        n = number(text, c["wmin"], min(c["wmax"], u.ref))
        return (
            v.block(tr("Подтвердите заявку"), Сумма=rub(n), Останется=rub(u.ref - n))
            .note(DEMO)
            .btn(tr("Подтвердить"), "request", 0, n, icon="confirm")
            .back("withdraw", cancel=["profile"])
        )
    if key == "request":
        pid, state = args
        p = db[Payment][pid] if pid else withdraw(db, u, state)
        if p.uid != u.id or p.kind != "withdraw":
            raise ValueError
        if state == "cancel" and p.status == "waiting":
            resolve(db, u, p, state)
        v.block(
            tr("Заявка #{0}", p.id),
            Сумма=rub(p.amount),
            Дата=date(p.date),
            Статус=WITHDRAW[p.status],
        )
        if p.status == "waiting":
            v.btn(tr("Отменить заявку"), "request", p.id, "cancel", icon="cancel")
        return v.back("bills", "withdraw", 0)
    raise ValueError
