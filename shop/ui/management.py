from datetime import timedelta

from .. import ton
from ..admin import apply, promo_values, setting
from ..catalog import units
from ..config import settings
from ..icons import ICONS, icon_id
from ..loyalty import completed, spent, tier
from ..models import (
    Activation,
    Audit,
    Entry,
    Order,
    Payment,
    Product,
    Promo,
    RocketInvoice,
    Ticket,
    User,
)
from .account import operations, opfilter, referral_stats
from .base import View, b, date, e, number, on, pct, rub
from .buy import history, receipt
from .community import respond, thread
from .deposits import (
    METHOD,
    STATES,
    bank_total,
    payout_detail,
    rate_text,
    ton_rate,
    usdt,
)
from .locale_ru import tr
from .payments import systems
from .projects import projects
from .reports import report
from .texts import FIELDS, OP, PAGES, STATUS, TYPES, WITHDRAW

PROPS = dict(
    name=tr("Название"),
    price=tr("Цена"),
    description=tr("Описание"),
    after_purchase=tr("Сообщение после покупки"),
    format=tr("Формат"),
    stock=tr("Остаток"),
)
SKIP = dict(description=tr("Без описания"), after_purchase=tr("Без сообщения"))
ROOT = ["admin"]
ACTIONS = dict(
    manual=tr("Ручная выплата TON (GRAM)"),
    project=tr("Проект"),
    system=tr("Платёжная система"),
    start_link=tr("Стартовое сообщение"),
    convert=tr("Зачислить старый счёт"),
    pay=tr("Выплатить через xRocket"),
    reward=tr("Подтвердить реферальное начисление"),
    batch=tr("Добавить партию"),
    product=tr("Изменить товар"),
    setting=tr("Изменить настройку"),
    user=tr("Изменить профиль"),
    refund=tr("Вернуть заказ"),
    payment=tr("Изменить заявку"),
    ticket=tr("Изменить обращение"),
    review=tr("Модерация отзыва"),
    promo=tr("Сохранить промокод"),
    toggle=tr("Изменить активность"),
    reply=tr("Ответ поддержки"),
)


def listing(v, title, items, i, route, render):
    return (
        v.block(title)
        .paginate(list(reversed(list(items))), i, route, render)
        .btn(tr("В панель"), "admin", icon="back")
    )


def describe(action):
    kind, *a = action
    title = ACTIONS[kind]
    if kind == "manual":
        what = {
            "paid": tr("Подтверждаю, что уже отправил средства получателю."),
            "processing": tr("Закрепить заявку за мной для ручного перевода."),
            "reject": tr("Перевод не отправлен. Вернуть сумму пользователю."),
        }
        return f"{title} #{a[0]} · {what[a[1]]}"
    if kind == "project":
        return (
            tr("Удалить проект «{0}»?", a[1])
            if a[2] is None
            else tr("Проект «{0}» · {1}", a[1], a[2])
        )
    if kind == "system":
        name, key, value = a
        if key == "asysfee":
            return f"{name} · " + tr("Комиссия: {0}", pct(value))
        if key == "asysmove":
            return f"{name} · " + tr("Позиция: {0}", value)
        return f"{name} · {on(value)}"
    if kind == "start_link":
        return f"{title} · {a[0]}"
    if kind == "batch":
        return tr(
            "Добавить {0} · {1} шт. по {2}. Подтверждаю проверку содержимого и прав на распространение.",
            a[1],
            len(a[3]) if isinstance(a[3], list) else a[3],
            rub(a[2]),
        )
    if kind == "pay":
        if a[3] is None:
            return tr(
                "Выплатить {0} на карту РФ · заявка #{1} · Telegram ID {2}",
                rub(a[2]),
                a[0],
                a[1],
            )
        return f"{title} #{a[0]} · Telegram ID {a[1]} · {rub(a[2])} → {usdt(a[3])}"
    if kind == "reward":
        return tr(
            "Заказ {0} · Покупатель {1} · Оплачено {2} · Начислить {3} пользователю {4}",
            a[0],
            a[1],
            rub(a[2]),
            rub(a[4]),
            a[3],
        )
    if kind == "convert":
        return f"{title} #{a[0]} · Telegram ID {a[1]} · {rate_text(a[2])} · {rub(a[3])}"
    if kind == "setting":
        k, s = a
        return (
            title + " · " + (FIELDS[k] if k in FIELDS else PAGES[k][0]) + "\n" + str(s)
        )
    if kind in ("ticket", "payment", "review"):
        return f"{title} #{a[0]} · {(WITHDRAW if kind == 'payment' else STATUS)[a[1]]}"
    if kind == "product":
        if a[1] in SKIP and not a[2]:
            return f"{title} #{a[0]} · {SKIP[a[1]]}"
        return (
            f"{title} #{a[0]} · "
            + PROPS.get(a[1], tr("Статус"))
            + "\n"
            + str(STATUS.get(a[2], a[2]) if a[1] == "status" else a[2])
        )
    if kind == "user":
        return f"{title} #{a[0]} · " + (
            tr("Блокировка: ") + on(a[2]) if a[1] == "blocked" else f"{a[2]:+} ₽"
        )
    return title + " · " + " · ".join(map(str, a))


def reason(action, back, text=None):
    preview = e(describe(action)[:2800])
    return (
        View()
        .block(tr("Подтвердите изменение"))
        .note(preview)
        .btn(
            tr("Подтвердить"),
            "aapply",
            action,
            back,
            tr("Подтверждено администратором"),
            icon="confirm",
        )
        .back(*back, cancel=ROOT)
    )


def product_name(db, text, pid=0):
    if (
        len(text) > 48
        or "\n" in text
        or any(p.name == text and p.id != pid for p in db.all(Product))
    ):
        raise ValueError
    return text


def batch(db, key, args, text):
    v = View()
    if key == "abatch":
        return (
            v.block(tr("Новая партия"))
            .btn(tr("Создать позицию"), "anew", icon="plus")
            .btn(tr("Выбрать существующую"), "achoose", 0, icon="cart")
            .back("admin", cancel=ROOT)
        )
    if key == "achoose":
        return (
            v.block(tr("Выберите позицию"))
            .paginate(
                [p for p in db.all(Product) if p.status != "archive"],
                args[0],
                ["achoose"],
                lambda p: v.btn(p.name, "aprice", p.id, p.name, 0),
            )
            .back("abatch", cancel=ROOT)
        )
    if key == "anew":
        if text is None:
            return v.block(tr("Новая позиция · 1 из 6")).ask(
                tr("Введите точное уникальное название до 48 символов."),
                ["anew"],
                ["abatch"],
                ROOT,
            )
        key, args, text = ("aprice", [0, product_name(db, text), 0], None)
    pid, name, count, *rest = args
    files = count or []
    if not isinstance(files, list):
        raise ValueError
    if key == "aprice":
        options = rest[0] if rest else {}
        if text is None:
            v.block(tr("Цена · 2 из {0}", 4 if pid else 6), Товар=name)
            if pid:
                v.note(tr("Текущая цена: ") + rub(db[Product][pid].price))
            return v.ask(
                tr("Введите цену за единицу от 1 до 1 000 000 ₽."),
                ["aprice", *args],
                ["achoose", 0] if pid else ["anew"],
                ROOT,
            )
        price = number(text)
        key = "apreview" if files else "aunits" if pid else "afield"
        rest = [price, options, "description"]
        text = None
    price = rest[0]
    options = rest[1] if len(rest) > 1 else {}
    if key == "afield":
        field = rest[2]
        if len(rest) > 3:
            text = rest[3]
        if text is not None:
            if len(text) > 800:
                raise ValueError
            options = {**options, field: text}
            if field == "description":
                field = "after_purchase"
            else:
                key = "aunits"
            text = None
        if key == "afield":
            route = ["afield", pid, name, files, price, options, field]
            description = field == "description"
            back = (
                ["aprice", pid, name, files, options]
                if description
                else ["afield", pid, name, files, price, options, "description"]
            )
            v.block(
                tr("Описание · 3 из 6")
                if description
                else tr("Сообщение после покупки · 4 из 6"),
                Товар=name,
            )
            if options.get(field):
                v.note(e(options[field])).btn(
                    tr("Оставить текст"), *route, options[field], icon="confirm"
                )
            v.btn(SKIP[field], *route, "", icon="forward")
            return v.ask(
                tr("Введите описание товара")
                if description
                else tr("Введите сообщение после покупки"),
                route,
                back,
                ROOT,
            )
    if not pid and "description" not in options:
        options = {"description": "", "after_purchase": ""}
    if key == "aunits":
        if text is not None:
            if not isinstance(text, list):
                raise ValueError
            seen = {x["message"] for x in files}
            files = [*files, *(x for x in text if x["message"] not in seen)]
            if len(files) > 500:
                raise ValueError
        v.block(
            tr("Загрузка ZIP · 3 из 4") if pid else tr("Загрузка ZIP · 5 из 6"),
            Товар=name,
            Добавлено=len(files),
        )
        if files:
            v.note("\n".join(e(x["name"]) for x in files[-5:]))
            v.btn(
                tr("К предпросмотру"),
                "apreview",
                pid,
                name,
                files,
                price,
                options,
                icon="forward",
            )
        return v.ask(
            tr(
                "Отправьте ZIP-файлы по одному или группой. Один архив — одна единица товара. До 500 архивов по 20 МБ."
            ),
            ["aunits", pid, name, files, price, options],
            ["aprice", pid, name, files, options]
            if pid
            else ["afield", pid, name, files, price, options, "after_purchase"],
            ROOT,
        )
    count = len(files)
    number(count, 1, 500)
    v.block(
        tr("Новая партия товаров · 4 из 4")
        if pid
        else tr("Новая партия товаров · 6 из 6"),
        Название=name,
        Цена_за_единицу=rub(price),
        Количество=tr("{0} шт.", count),
        Стоимость_партии=rub(price * count),
    )
    if not pid:
        for field in SKIP:
            if options.get(field):
                v.block(PROPS[field]).note(e(options[field]))
            else:
                v.note(SKIP[field])
    v.btn(
        tr("Подтвердить добавление"),
        "areason",
        ["batch", pid, name, price, files, options],
        ["apreview", pid, name, files, price, options],
        icon="confirm",
    )
    if count < 500:
        v.btn(
            tr("Добавить ещё"), "aunits", pid, name, files, price, options, icon="plus"
        )
    return v.btn(
        tr("Изменить цену"), "aprice", pid, name, files, options, icon="tag"
    ).back("aunits", pid, name, files, price, options, cancel=ROOT)


def format_setting(k, val):
    if isinstance(val, bool):
        return on(val)
    if k == "fee":
        return pct(val)
    if k in ("low", "high", "wmin", "wmax"):
        return rub(val)
    if k in ("refs", "tiers"):
        return "\n".join((f"{name} · {rub(low)} · {pct(r)}" for name, low, r in val))
    if k == "icons":
        return "\n".join(
            (
                f"{name} · {label} = {icon_id(name, val)}"
                for name, label in ICONS.items()
            )
        )
    return val or tr("Не задано")


def manage(db, u, key, args, text):
    v = View()
    if key.startswith("aproject"):
        return projects(db, key, args, text)
    if key.startswith("asys"):
        return systems(db, u, key, args, text)
    if key == "admin":
        return report(db, dashboard=True)
    if key == "astats":
        return report(db, *args)
    if key == "areason":
        return reason(*args, text)
    if key == "aapply":
        action, back, why = args
        apply(db, u, action, why)
        if action[0] == "manual":
            v = payout_detail(db, u, action[1], True)
            if action[2] in ("paid", "reject"):
                v.request = ["ton_result", action[1], action[2]]
            return v
        if action[0] == "pay":
            v.request = ["payout", action[1], "submit"]
            return v.block(tr("Проверка выплаты")).back("apayments", 0)
        if action[0] == "batch":
            back = ["aproducts", 0]
        if action[0] == "promo":
            back = ["apromos", 0]
        return (
            v.block(tr("Изменения сохранены"))
            .btn(tr("Вернуться"), *back, icon="back")
            .btn(tr("В панель"), "admin", icon="settings")
        )
    if key in ("abatch", "achoose", "anew", "aprice", "afield", "aunits", "apreview"):
        return batch(db, key, args, text)
    if key in ("aproducts", "aarchive"):
        archived = key == "aarchive"
        if not archived:
            v.btn(tr("Добавить товары"), "abatch", icon="plus")
            if any(p.status == "archive" for p in db.all(Product)):
                v.btn(tr("Архив"), "aarchive", 0, icon="history")
        else:
            v.btn(tr("Товары"), "aproducts", 0, icon="back")
        return listing(
            v,
            tr("Архив") if archived else tr("Товары"),
            [p for p in db.all(Product) if (p.status == "archive") == archived],
            args[0],
            [key],
            lambda p: v.btn(f"{p.name} · {STATUS[p.status]}", "aproduct", p.id),
        )
    if key in ("aproduct", "aedit"):
        p = db[Product][args[0]]
        back = ["aproduct", p.id]
        n = len(units(db, p))
        if key == "aedit":
            k = args[1]
            if k not in PROPS:
                raise ValueError
            if text is None and k in SKIP:
                if getattr(p, k):
                    v.block(PROPS[k]).note(e(getattr(p, k)))
                    v.btn(
                        SKIP[k],
                        "areason",
                        ["product", p.id, k, ""],
                        back,
                        icon="delete",
                    )
                return v.ask(
                    tr("Введите описание товара")
                    if k == "description"
                    else tr("Введите сообщение после покупки"),
                    ["aedit", p.id, k],
                    back,
                    ROOT,
                )
            if text is None:
                hint = {
                    "name": tr("Уникальное, до 48 символов"),
                    "price": tr("От 1 до 1 000 000 ₽"),
                    "stock": tr(
                        "Укажите меньший остаток. Для увеличения загрузите новую партию ZIP."
                    ),
                    "format": tr("До 20 символов"),
                }.get(k, tr("До 800 символов"))
                return (
                    v.block(PROPS[k])
                    .note(e(n if k == "stock" else getattr(p, k)))
                    .ask(
                        tr("Введите новое значение. ") + hint,
                        ["aedit", p.id, k],
                        back,
                        ROOT,
                    )
                )
            val = text
            if k == "name":
                val = product_name(db, text, p.id)
            elif k == "price":
                val = number(text)
            elif k == "stock":
                val = number(text, 0, 5000)
            elif len(text) > (20 if k == "format" else 800):
                raise ValueError
            return reason(["product", p.id, k, val], back)
        orders = [o for o in completed(db) if o.pid == p.id]
        v.block(
            p.name,
            Цена=rub(p.price),
            Остаток=n,
            Продано=sum(o.qty for o in orders),
            Оборот=rub(sum(o.amount for o in orders)),
            Статус=STATUS[p.status],
            Формат=p.format,
        )
        if p.description:
            v.block(tr("Описание")).note(e(p.description))
        if p.after_purchase:
            v.block(PROPS["after_purchase"]).note(e(p.after_purchase))
        buttons = [
            b(label, "aedit", p.id, k, icon="settings") for k, label in PROPS.items()
        ]
        for i in range(0, len(buttons), 2):
            v.row(*buttons[i : i + 2])
        for state, label in [
            ("visible", tr("В каталог")),
            ("hidden", tr("Скрыть")),
            ("archive", tr("Архивировать")),
        ]:
            if state != p.status:
                v.btn(label, "areason", ["product", p.id, "status", state], back)
        return v.back("aproducts", 0)
    if key == "ausers":
        v.btn(tr("Поиск по ID или никнейму"), "asearch", icon="search")
        return listing(
            v,
            tr("Пользователи"),
            [user for user in db.all(User) if user.id > 0],
            args[0],
            [key],
            lambda x: v.btn(f"{x.name} · {x.id}", "auser", x.id, icon="user"),
        )
    if key == "asearch":
        if text is None:
            return v.block(tr("Поиск")).ask(
                tr("Введите Telegram ID или @username."),
                ["asearch"],
                ["ausers", 0],
                ROOT,
            )
        found = [
            x
            for x in db.all(User)
            if str(x.id) == text
            or x.name.lstrip("@").lower() == text.lstrip("@").lower()
        ]
        if not found:
            return v.block(tr("Пользователь не найден")).back("asearch")
        key, args = ("auser", [found[0].id])
    if key in ("auser", "abalance", "aops", "afilter", "auserorders", "arefs"):
        x = db[User][args[0]]
        back = ["auser", x.id]
        if key == "aops":
            return operations(db, x, *args[1:], admin=True)
        if key == "afilter":
            return opfilter(x, True)
        if key == "auserorders":
            return history(db, x, args[1], True)
        if key == "arefs":
            return referral_stats(v, db, x).back(*back)
        if key == "abalance":
            if text is None:
                return v.block(
                    tr("Изменение основного баланса"), Сейчас=rub(x.cash)
                ).ask(
                    tr("Введите изменение, например 500 или −100."),
                    ["abalance", x.id],
                    back,
                    ROOT,
                )
            change = int(text.replace("−", "-"))
            if not 0 < abs(change) <= 1000000 or x.cash + change < 0:
                raise ValueError
            return reason(["user", x.id, "cash", change], back)
        v.block(
            tr("Пользователь"),
            Telegram_ID=x.id,
            Никнейм=x.name,
            Регистрация=date(x.date),
            Статус=tr("Заблокирован") if x.blocked else tr("Активен"),
            Заказов=len(completed(db, x)),
            Потрачено=rub(spent(db, x)),
        ).block(
            tr("Балансы"),
            Основной=rub(x.cash),
            Реферальный=rub(x.ref),
            Бонусы=rub(x.bonus),
        ).block(
            tr("Уровни"),
            Персональная_скидка=tier(db, x)[0][0],
            Реферальная_программа=tier(db, x, True)[0][0],
        )
        v.row(
            b(tr("История заказов"), "auserorders", x.id, 0, icon="history"),
            b(tr("История операций"), "aops", x.id, icon="history"),
        ).btn(tr("Изменить основной баланс"), "abalance", x.id, icon="wallet").btn(
            tr("Реферальная статистика"), "arefs", x.id, icon="group"
        )
        if x.id != u.id:
            v.btn(
                tr("Разблокировать") if x.blocked else tr("Заблокировать"),
                "areason",
                ["user", x.id, "blocked", not x.blocked],
                back,
                icon="user",
            )
        return v.back("ausers", 0)
    if key == "aorders":
        return listing(
            v,
            tr("Заказы"),
            [o for o in db.all(Order) if o.uid > 0],
            args[0],
            [key],
            lambda o: v.btn(
                f"#{o.id} · {o.name} · {STATUS[o.status]}",
                "aorder",
                o.id,
                [key, args[0]],
            ),
        )
    if key == "aorder":
        o = db[Order][args[0]]
        receipt(v, o).btn(tr("Покупатель"), "auser", o.uid, icon="user")
        if o.status == "done" and o.id > db.cfg.get("last_demo_order", 0):
            v.btn(
                tr("Оформить возврат"),
                "areason",
                ["refund", o.id],
                [key, *args],
                icon="wallet",
            )
        return v.back(*args[1])
    if key == "axinvoices":
        rows = [
            x for x in db.all(RocketInvoice) if x.testnet == settings.xrocket_testnet
        ]
        v.block(
            tr("Пополнения"),
            Зачислено=rub(sum(x.rubles for x in rows if x.credited_at)),
        )
        return listing(
            v,
            tr("Счета на пополнение"),
            rows,
            args[0],
            [key],
            lambda x: v.btn(
                f"#{x.id} · {METHOD[x.method]} · {rub(x.rubles) if x.rubles else usdt(x.cents)} · {STATES[x.status]}",
                "axinvoice",
                x.id,
            ),
        )
    if key == "axconvert":
        v.request = ["rate", "legacy", args[0]]
        return v.block(tr("Запрос в xRocket")).back("axinvoice", args[0])
    if key == "axinvoice":
        x = db[RocketInvoice][args[0]]
        if x.testnet != settings.xrocket_testnet:
            raise ValueError
        if x.bank_error:
            v.block("Banka Bot", Код_ошибки=x.bank_error)
        if x.status == "paid" and not x.credited_at and not x.rate:
            v.note(
                tr(
                    "Старый счёт без курса. Подтвердите пересчёт по текущему курсу без повторной комиссии."
                )
            ).btn(tr("Пересчитать в рубли"), "axconvert", x.id, icon="wallet")
        return (
            v.block(
                tr("Счёт на пополнение #{0}", x.id),
                Способ=METHOD[x.method],
                Рубли=rub(x.rubles) if x.rubles else "—",
                Курс=ton_rate(x.rate)
                if x.method == "ton"
                else rate_text(x.rate)
                if x.rate
                else "—",
                Покупатель=x.uid,
                Сумма=ton.grams(x.cents)
                if x.method == "ton"
                else usdt(x.cents)
                if x.method == "xrocket"
                else bank_total(x.cents),
                Дата=date(x.date),
                Статус=STATES[x.status],
                ID_платежа=x.provider_id or "—",
                Номер_запроса=x.reference,
            )
            .btn(tr("Покупатель"), "auser", x.uid, icon="user")
            .back("axinvoices", 0)
        )
    if key == "afinance":
        if (
            settings.xrocket_token
            or settings.banka_api_key
            or ton.enabled()
            or db[RocketInvoice]
        ):
            v.btn(tr("Счета на пополнение"), "axinvoices", 0, icon="wallet")
        return listing(
            v,
            tr("Финансы"),
            [x for x in db.all(Entry) if x.id > db.cfg.get("last_demo_entry", 0)],
            args[0],
            [key],
            lambda x: v.btn(
                f"{date(x.date)} · {OP[x.kind]} · {rub(x.amount)} · {x.uid}",
                "auser",
                x.uid,
                icon="wallet",
            ),
        )
    if key == "apayments":
        return listing(
            v,
            tr("Заявки на вывод"),
            [p for p in db.all(Payment) if p.kind == "withdraw" and p.reference],
            args[0],
            [key],
            lambda p: v.btn(
                f"#{p.id} · {rub(p.amount)} · {WITHDRAW[p.status]}", "apayment", p.id
            ),
        )
    if key == "apcheck":
        v.request = ["payout", args[0], "check"]
        return v.block(tr("Проверка выплаты")).back("apayments", 0)
    if key == "apayment":
        return payout_detail(db, u, args[0], True)
    if key == "atickets":
        return listing(
            v,
            tr("Обращения"),
            db.all(Ticket),
            args[0],
            [key],
            lambda t: v.btn(
                f"#{t.id} · {t.category} · {STATUS[t.status]}", "athread", t.id
            ),
        )
    if key == "athread":
        return thread(db, u, *args, admin=True)
    if key == "areply":
        result = respond(db, u, args[0], text, True)
        if text:
            db.add(
                Audit,
                uid=u.id,
                action="reply",
                reason=tr("Ответ на обращение"),
                details={"args": args},
            )
        return result
    if key == "apromos":
        v.btn(tr("Создать промокод"), "acode", 0, icon="plus")
        return listing(
            v,
            tr("Промокоды"),
            db.all(Promo),
            args[0],
            [key],
            lambda p: v.btn(
                f"{p.name} · {on(p.active)}", "apromo", p.id, icon="percent"
            ),
        )
    if key == "apromo":
        p = db[Promo][args[0]]
        v.block(
            tr("Промокод"),
            Код=p.name,
            Тип=TYPES[p.kind],
            Размер=f"{p.value}%" if p.kind == "percent" else rub(p.value),
            Действует_по=date(p.expires - timedelta(days=1)),
            Активаций=sum(a.code == p.id for a in db.all(Activation)),
            Лимит=p.limit,
            На_человека=p.personal,
            Минимум=rub(p.minimum),
            Активность=on(p.active),
        )
        return (
            v.btn(tr("Изменить"), "acode", p.id, icon="settings")
            .btn(
                tr("Отключить") if p.active else tr("Включить"),
                "areason",
                ["toggle", p.id, not p.active],
                [key, p.id],
            )
            .back("apromos", 0)
        )
    if key == "acode":
        pid = args[0]
        back = ["apromo", pid] if pid else ["apromos", 0]
        if text is None:
            v.block(tr("Параметры промокода")).note(
                tr(
                    "Название | тип | размер | по дату | лимит | на человека | минимум покупки\n\nbonus — бонус, percent — процент, fixed — скидка в рублях."
                )
            )
            if pid:
                p = db[Promo][pid]
                v.note(
                    f"<code>{p.name}|{p.kind}|{p.value}|{date(p.expires - timedelta(days=1))}|{p.limit}|{p.personal}|{p.minimum}</code>"
                )
            return v.ask(
                tr(
                    "Введите строку по образцу\n<code>ART10|percent|10|31.12.2030|100|1|250</code>"
                ),
                [key, pid],
                back,
                ROOT,
            )
        data = promo_values(text)
        if any(p.name == data["name"] and p.id != pid for p in db.all(Promo)):
            raise ValueError
        return reason(["promo", pid, text], back)
    if key in ("ainfo", "asettings"):
        info = key == "ainfo"
        v.block(tr("Информация") if info else tr("Настройки"))
        if info:
            v.btn(tr("Наши проекты"), "aprojects", 0, icon="group")
        else:
            v.btn(tr("Платёжные системы"), "asystems", icon="wallet")
            v.btn(tr("Стартовые сообщения"), "alinks", 0, icon="edit")
        for k in PAGES if info else FIELDS:
            if k in ("fee", "rocket"):
                continue
            label = PAGES[k][0] if info else FIELDS[k]
            val = format_setting(k, db.cfg[k])
            v.btn(
                label if len(val) > 23 else f"{label} · {val}",
                "aset",
                k,
                icon="settings",
            )
        if not info:
            v.btn(tr("Информационные страницы"), "ainfo", icon="info").btn(
                tr("Журнал действий"), "aaudit", 0, icon="history"
            )
        return v.back("admin")
    if key == "aset":
        k = args[0]
        val = db.cfg[k]
        back = ["ainfo" if k in PAGES else "asettings"]
        v.block(PAGES[k][0] if k in PAGES else FIELDS[k]).note(
            (
                f"<code>{e(format_setting(k, val))}</code>"
                if k == "icons"
                else e(format_setting(k, val))
            )
        )
        if isinstance(val, bool):
            return v.btn(
                tr("Отключить") if val else tr("Включить"),
                "areason",
                ["setting", k, on(not val)],
                [key, k],
            ).back(*back)
        if text is None:
            hint = {
                "news": tr(
                    "Введите ссылку на канал или «-», чтобы вернуть https://t.me/tgbuyinfo."
                ),
                "icons": tr(
                    "По одному ключу на строку, например cart=ID. Для удаления cart=-. Нужны проверенные ID TgAndroidIcons."
                ),
                "fee": tr("Процент от 0 до 100, например 1,5."),
            }.get(k, tr("Введите новое значение."))
            if k in ("tiers", "refs"):
                hint = (
                    tr("Введите пороги и проценты в порядке уровней.\n<code>")
                    + "; ".join((f"{n}:{r / 100:g}" for _, n, r in val))
                    + "</code>"
                )
            return v.ask(hint, [key, k], back, ROOT)
        setting(db.cfg, k, text)
        return reason(["setting", k, text], [key, k])
    if key == "aaudit":
        return (
            v.block(tr("Журнал действий"))
            .paginate(
                list(reversed(list(db.all(Audit)))),
                args[0],
                [key],
                lambda a: v.note(
                    f"<b>{date(a.date)} · {a.uid}</b>\n{e(describe([a.action, *a.details['args']])[:180])}\n{e(a.reason)}"
                ),
                5,
            )
            .back("asettings")
        )
    raise ValueError
