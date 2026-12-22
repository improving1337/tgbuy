from urllib.parse import quote

from ..channels import balances
from ..finance import activate, reserve
from ..loyalty import completed, earned, invites, spent, tier
from ..models import Activation, Entry, Promo, now
from .base import View, b, date, e, pct, rub
from .locale_ru import tr
from .texts import OP, OPS, TYPES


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
        if x.id > db.cfg.get("last_demo_entry", 0)
        and x.uid == u.id
        and (k in ("all", x.kind) or (k == "withdraw" and x.kind == "release"))
    ]
    route = ["aops", u.id] if admin else ["ops"]
    v.btn(tr("Фильтр"), "afilter" if admin else "opfilter", u.id, icon="settings")

    if not admin:
        v.btn(tr("История счетов"), "xhistory", 0, icon="history")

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
        Пополняли_баланс=active,
    ).block(
        tr("Статистика"),
        Всего_заработано=rub(total),
        Доступно_для_вывода=rub(sum(balances(db.cfg, u).values())),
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
            Реферальный_баланс=rub(u.ref),
            Доступно_для_вывода=rub(sum(balances(db.cfg, u).values())),
        )
        if reserve(db, u):
            money[tr("В_резерве")] = rub(reserve(db, u))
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
        v.btn(tr("Пополнить баланс"), "deposit", icon="wallet")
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
            .btn("В меню", "home", icon="home")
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
    if key == "refs":
        link = f"https://t.me/{bot}?start=ref_{u.id}"
        v.note("💸 <b>Приглашайте друзей</b>")
        v.note(f"Получайте <b>{pct(ref[2])}</b> от каждого пополнения ваших друзей.")
        available = sum(balances(c, u).values())
        v.note(
            f"👥 Приглашено: <b>{invites(db, u)[0]}</b>\n"
            f"💰 Заработано: <b>{rub(earned(db, u))}</b>\n"
            f"💳 Доступно к выводу: <b>{rub(available)}</b>"
        )
        v.note(f"🔗 Ваша ссылка\n<code>{e(link)}</code>")
        return (
            v.btn(
                "📤 Поделиться ссылкой",
                "url",
                "https://t.me/share/url?url=" + quote(link, safe=""),
                icon="symbol",
            )
            .btn("💳 Вывести деньги", "withdraw", icon="symbol")
            .btn("📊 Статистика и уровни", "levels", icon="symbol")
            .row(b("Профиль", "profile", icon="user"), b("В меню", "home", icon="home"))
        )
    if key == "levels":
        referral_stats(v, db, u)
        return (
            levels(v, c["refs"])
            .btn(tr("История начислений"), "ops", "reward", icon="history")
            .back("refs")
        )
    if key == "ops":
        return operations(db, u, *args)
    if key == "opfilter":
        return opfilter(u)
    if key == "promo":
        if text is None:
            v.block(tr("Промокод"))
            for a in db.all(Activation):
                if a.uid == u.id and (not a.used):
                    promo = db[Promo][a.code]
                    if promo.active and promo.expires > now():
                        v.note(
                            tr(
                                "{0} · {1} · от {2}",
                                f"<code>{e(promo.name)}</code>",
                                TYPES[promo.kind],
                                rub(promo.minimum),
                            )
                        )
                        if len(v.text) > 1800:
                            break
            return v.ask(
                tr("Введите промокод магазина."),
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
    raise ValueError
