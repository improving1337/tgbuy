import re
from decimal import Decimal
from time import time

from .. import banka
from ..config import settings
from ..deposits import create, create_bank, invoices
from ..finance import converted, from_usdt, quote, reserve, resolve, withdraw
from ..models import Payment, RocketInvoice
from ..xrocket import PENDING, amount
from .base import View, b, date, e, number, pct, rub
from .locale_ru import tr
from .texts import WITHDRAW

STATES = {
    "creating": tr("Ожидает ответа платёжной системы"),
    "active": tr("Ожидает оплаты"),
    "paid": tr("Оплачен"),
    "partially_paid": tr("Частичная оплата"),
    "expired": tr("Истёк срок действия"),
    "cancelled": tr("Отменён"),
}


METHOD = {"sbp": tr("СБП"), "card": tr("Карта"), "xrocket": "xRocket"}


def bank_total(cents):
    whole, fraction = divmod(cents, 100)
    value = f"{whole:,}".replace(",", " ")
    return value + (f".{fraction:02d}" if fraction else "") + " ₽"


def reminder(bill):
    if bill.status == "active":
        return tr(
            "⏳ <b>Оплата не подтверждена</b>\n\n💰 Сумма: {0}\n💳 Способ: {1}\n\nЕсли вы уже оплатили счёт, не платите повторно. Проверьте статус в истории счетов или напишите в поддержку.",
            rub(bill.rubles),
            METHOD[bill.method],
        )
    return tr(
        "❌ <b>Платёж не прошёл</b>\n\n💰 Сумма: {0}\n💳 Способ: {1}\n\nДеньги не списались — можно попробовать ещё раз. Если списание видно в банке — напишите в поддержку, разберёмся.",
        rub(bill.rubles),
        METHOD[bill.method],
    )


BANK_ERRORS = {
    "extra_fee": tr(
        "Banka Bot добавил вторую комиссию. Оплата остановлена. Выберите другой способ или обратитесь в поддержку."
    ),
    "amount_not_supported": tr("Сумма вне лимитов Banka Bot. Введите другую сумму."),
    "method_unavailable": tr(
        "Banka Bot не поддерживает этот способ для выбранной суммы или магазина. Выберите другой способ."
    ),
    "unauthorized": tr(
        "Banka Bot отклонил авторизацию магазина. Сообщите в поддержку."
    ),
    "payments_closed": tr(
        "Banka Bot отключил приём платежей для магазина. Выберите другой способ."
    ),
    "invalid_request": tr(
        "Banka Bot отклонил запрос на создание счёта. Сообщите номер счёта поддержке."
    ),
}


def bank_detail(u, item, failed):
    v = View()
    if item.bank_error:
        return (
            v.block(tr("Счёт #{0} не создан", item.id))
            .note(BANK_ERRORS[item.bank_error])
            .btn(tr("Пополнить баланс"), "deposit", icon="wallet")
            .btn(tr("Поддержка"), "help", icon="support")
        )
    if item.status == "active":
        v.block(tr("Платёж создан!")).note(
            tr(
                "Пополнение баланса → <b>{0}</b>\nСпособ: <b>{1}</b>\nК оплате: <b>{2}</b>",
                e(u.name if u.name != "—" else u.id),
                METHOD[item.method],
                bank_total(item.cents),
            )
        )
        v.note(
            tr(
                "После оплаты на баланс автоматически поступит <b>{0}</b>.",
                rub(item.rubles),
            )
        )
        if item.cents != item.rubles * (100 + banka.FEE):
            v.note(
                tr(
                    "Комиссия по счёту Banka Bot: <b>{0}</b>. Проверьте итог перед оплатой.",
                    bank_total(item.cents - item.rubles * 100),
                )
            )
        if not failed:
            v.btn(tr("Оплатить"), "url", item.link, icon="wallet")
    else:
        v.block(
            tr("Счёт на пополнение #{0}", item.id),
            Способ=METHOD[item.method],
            Сумма=rub(item.rubles),
            К_оплате=bank_total(item.cents),
            Статус=STATES[item.status],
        )
        if item.credited_at:
            v.block(
                tr("Зачислено на основной баланс"),
                Сумма=rub(item.rubles),
                Основной_баланс=rub(u.cash),
            )
        elif item.status in ("cancelled", "expired"):
            v.note(
                tr("Срок оплаты истёк. Создайте новый счёт.")
                if item.status == "expired"
                else tr("Счёт отменён. Создайте новый счёт.")
            ).btn(tr("Пополнить баланс"), "deposit", icon="wallet")
    if failed:
        v.note(tr("Не удалось проверить статус. Повторите проверку позже."))
    if item.status in PENDING:
        v.btn(tr("Проверить оплату"), "xcheck", item.id, icon="refresh")
    return v.btn(tr("В меню"), "home", icon="back")


def usdt(cents):
    return amount(cents).replace(".", ",") + " USDT"


def mode():
    return tr("Тестовая сеть xRocket") if settings.xrocket_testnet else "xRocket Pay"


def rate_text(rate):
    return f"1 USDT = {rate.replace('.', ',')} ₽"


def available(db):
    return settings.xrocket_token and db.cfg["rocket"]


def detail(db, u, identifier, failed=False):
    item = db[RocketInvoice][identifier]
    if item.uid != u.id or item.testnet != settings.xrocket_testnet:
        raise ValueError
    if item.method in banka.METHODS:
        return bank_detail(u, item, failed)
    fee = (
        item.fee_kopecks if item.fee_kopecks is not None else (item.fee_rub or 0) * 100
    )
    gross = bank_total((item.rubles or 0) * 100 + fee)
    if item.status == "active" and item.link and item.rubles:
        v = View().block(tr("Платёж создан!"))
        v.note(
            tr(
                "Пополнение баланса → <b>{0}</b>\nК оплате: <b>{1} USDT</b> (≈ {2})",
                e(u.name if u.name != "—" else u.id),
                amount(item.cents),
                gross,
            )
        )
        v.note(
            tr(
                "После оплаты на баланс автоматически поступит <b>{0}</b>.",
                rub(item.rubles),
            )
        )
        if item.testnet:
            v.note(tr("Тестовая сеть xRocket"))
        if failed:
            v.note(tr("Не удалось проверить статус. Повторите проверку позже."))
        return (
            v.btn(tr("Оплатить"), "url", item.link, icon="wallet")
            .btn(tr("Проверить оплату"), "xcheck", identifier, icon="refresh")
            .btn(tr("В меню"), "home", icon="back")
        )
    v = View().block(
        tr("Счёт на пополнение #{0}", item.id),
        **(
            dict(
                Сумма=rub(item.rubles),
                Комиссия=bank_total(fee),
                Итого=gross,
                Курс=rate_text(item.rate),
            )
            if item.rate
            else {}
        ),
        xRocket=usdt(item.cents),
        Дата=date(item.date),
        Статус=STATES[item.status],
    )
    if failed:
        v.note(
            tr(
                "Не удалось получить подтверждение xRocket. Проверьте этот счёт позднее. Не оплачивайте повторно."
            )
        )
    elif item.status == "active" and item.link:
        v.btn(tr("Перейти к оплате"), "url", item.link, icon="wallet")
    elif item.credited_at:
        v.block(
            tr("Зачислено на основной баланс"),
            Сумма=rub(item.rubles),
            Основной_баланс=rub(u.cash),
        )
    elif item.status == "paid":
        v.note(tr("Курс старого счёта должен подтвердить администратор.")).btn(
            tr("Поддержка"), "help", icon="support"
        )
    if item.status in PENDING and settings.xrocket_token:
        v.btn(tr("Проверить оплату"), "xcheck", identifier, icon="refresh")
        if item.status == "active":
            v.btn(tr("Отменить счёт"), "xcancel", identifier, icon="cancel")
    return v.back("deposit")


def payout_detail(db, u, pid, admin=False, failed=False):
    p = db[Payment][pid]
    if p.kind != "withdraw" or not admin and p.uid != u.id:
        raise ValueError
    v = View().block(
        tr("Заявка #{0}", pid),
        Telegram_ID=p.uid,
        Сумма=rub(p.amount),
        **(dict(Курс=rate_text(p.rate), К_выплате=usdt(p.cents)) if p.rate else {}),
        Дата=date(p.date),
        Статус=WITHDRAW[p.status],
    )
    if not p.reference:
        v.note(tr("Архивная заявка."))
    else:
        v.note(mode())
        if admin:
            v.block(
                tr("Сверка выплаты"),
                clientPayoutId=p.reference,
                ID_xRocket=p.provider_id or "—",
            )
        if failed:
            v.note(
                tr("Статус не подтверждён. Сумма остаётся в резерве до ответа xRocket.")
            )
        if p.status == "sending":
            v.btn(
                tr("Проверить выплату"),
                "apcheck" if admin else "xpcheck",
                pid,
                icon="refresh",
            )
        if admin and p.status in ("waiting", "processing"):
            if available(db):
                v.btn(
                    tr("Выплатить через xRocket"),
                    "areason",
                    ["pay", pid, p.uid, p.amount, p.cents],
                    ["apayment", pid],
                    icon="confirm",
                )
            for s in ("processing", "reject", "cancel"):
                if s != p.status:
                    v.btn(
                        WITHDRAW[s], "areason", ["payment", pid, s], ["apayment", pid]
                    )
        elif not admin and p.status == "waiting":
            v.btn(tr("Отменить заявку"), "xrevoke", pid, icon="cancel")
    return v.back("apayments" if admin else "xrequests", 0)


def preview(db, u, purpose, n, rate):
    back = ["withdraw" if purpose == "out" else "xamount"]
    if purpose == "legacy":
        back = ["axinvoice", n]
    if not rate:
        return (
            View()
            .block(tr("Курс xRocket недоступен"))
            .note(tr("Повторите попытку позже. Баланс не изменён."))
            .back(*back, cancel=["profile"])
        )
    until = int(time()) + 120
    if purpose == "legacy":
        item = db[RocketInvoice][n]
        if (
            item.credited_at
            or item.rate
            or item.status != "paid"
            or item.testnet != settings.xrocket_testnet
        ):
            raise ValueError
        from .management import reason

        return reason(
            ["convert", n, item.uid, rate, converted(item.cents, rate), until],
            ["axinvoice", n],
        )
    out = purpose == "out"
    exact = None
    try:
        if purpose == "usdt":
            exact = cents = n
            n, fee = from_usdt(db.cfg, cents, rate)
        else:
            fee, cents = quote(db.cfg, n, rate, out)
    except ValueError:
        return (
            View()
            .block(tr("Сумма вне диапазона xRocket"))
            .note(tr("Проверьте рублёвые лимиты магазина и введите другую сумму."))
            .back(*back, cancel=["profile"])
        )
    if not out:
        try:
            bill = create(db, u, n, rate, fee, exact)
        except ValueError:
            return (
                View()
                .block(tr("Проверьте лимиты и открытые счета"))
                .btn(tr("История счетов"), "xhistory", 0)
                .back("deposit")
            )
        v = View()
        v.request = ["invoice", bill.id, "create"]
        return v
    v = View().block(
        tr("Подтвердите заявку"),
        Сумма=rub(n),
        Telegram_ID=u.id,
        Источник=tr("Реферальный баланс"),
        Курс=rate_text(rate),
        К_выплате=usdt(cents),
    )
    v.note(mode() + " · " + tr("Подтвердите курс в течение 2 минут."))
    return v.btn(
        tr("Подтвердить"),
        "xwithdraw",
        n,
        rate,
        fee,
        until,
        exact,
        icon="confirm",
    ).back(*back, cancel=["profile"])


def deposits(db, u, key, args, text):
    v = View()
    c = db.cfg
    if key == "deposit":
        v.block(tr("Пополнение баланса")).note(
            tr("Текущий баланс: <b>{0}</b>", rub(u.total))
        )
        if available(db) or banka.enabled():
            v.note(
                tr("Чтобы пополнить баланс, выберите способ оплаты из вариантов ниже.")
            )
        if available(db):
            provider = mode() if settings.xrocket_testnet else "xRocket"
            v.btn(f"{provider} [{c['fee'] / 100:g}%]", "xamount", icon="wallet")
        if banka.enabled():
            for method in banka.METHODS:
                v.btn(
                    f"{METHOD[method]} [{banka.FEE}%]", "xbank", method, icon="wallet"
                )
        if not v.rows:
            v.note(tr("Способы пополнения временно недоступны.")).btn(
                tr("Связаться с поддержкой"), "help", icon="support"
            )
        return v.btn(tr("Отмена"), "profile", icon="cancel")
    if key == "xbank":
        method, *choice = args
        if method not in banka.METHODS or not banka.enabled():
            return v.block(tr("Способы пополнения временно недоступны.")).back(
                "deposit"
            )
        low, high = c["low"], min(c["high"], banka.MAX_CREDIT)
        if not choice and text is None:
            v.block(
                tr("Пополнение через {0}", METHOD[method]),
                Комиссия=f"{banka.FEE}%",
                Минимум=rub(low),
                Максимум=rub(high),
            )
            for group in ((100, 250, 500), (1000, 2500, 5000)):
                buttons = [
                    b(rub(n), key, method, n, icon="wallet")
                    for n in group
                    if low <= n <= high
                ]
                if buttons:
                    v.row(*buttons)
            return v.ask(
                tr(
                    "Введите сумму зачисления в целых рублях. Точную сумму с комиссией покажем перед оплатой."
                ),
                [key, method],
                ["deposit"],
                ["profile"],
            )
        n = number(choice[0] if choice else text, low, high)
        try:
            bill = create_bank(db, u, n, method)
        except ValueError:
            return (
                v.block(tr("Проверьте лимиты и открытые счета"))
                .btn(tr("История счетов"), "xhistory", 0)
                .back("deposit")
            )
        v.request = ["invoice", bill.id, "create"]
        return v.block(tr("Создаём счёт")).back("deposit")
    if key == "xhistory":
        v.block(tr("История счетов"))

        def line(x):
            value = rub(x.rubles) if x.rubles else usdt(x.cents)
            v.btn(
                f"#{x.id} · {METHOD[x.method]} · {value} · {STATES[x.status]}",
                "xdetail",
                x.id,
            )

        return v.paginate(invoices(db, u), args[0], ["xhistory"], line).btn(
            tr("К пополнению"), "deposit", icon="back"
        )
    if key == "xrequests":
        rows = [
            p
            for p in reversed(list(db.all(Payment)))
            if p.uid == u.id and p.kind == "withdraw" and p.reference
        ]
        return (
            v.block(tr("Мои заявки"))
            .paginate(
                rows,
                args[0],
                ["xrequests"],
                lambda p: v.btn(
                    f"#{p.id} · {rub(p.amount)} · {WITHDRAW[p.status]}",
                    "xpdetail",
                    p.id,
                ),
            )
            .btn(tr("В профиль"), "profile", icon="back")
        )
    if key in ("xamount", "withdraw"):
        out = key == "withdraw"
        if out:
            v.block(
                tr("Вывод средств"),
                Доступно_для_вывода=rub(u.ref),
                Минимум=rub(c["wmin"]),
                Максимум=rub(c["wmax"]),
                В_обработке=rub(reserve(db, u)),
            ).btn(tr("Мои заявки"), "xrequests", 0, icon="history")
        if not available(db):
            return v.note(tr("Операции через xRocket временно недоступны.")).back(
                "profile"
            )
        if not args and text is None:
            if out:
                return v.ask(
                    tr(
                        "Введите сумму в рублях. После одобрения деньги поступят через xRocket на ваш Telegram ID."
                    ),
                    [key],
                    ["profile"],
                    ["profile"],
                )
            v.block(
                tr("Пополнение через xRocket Pay"),
                Комиссия=pct(c["fee"]),
                Минимум=rub(c["low"]),
                Максимум=rub(c["high"]),
            )
            v.note(
                tr(
                    "Зачисление в рублях. Комиссия включается в счёт. Вывод доступен только с реферального баланса."
                )
            )
            for group in ((100, 250, 500), (1000, 2500, 5000)):
                buttons = [
                    b(rub(n), key, n, icon="wallet")
                    for n in group
                    if c["low"] <= n <= c["high"]
                ]
                if buttons:
                    v.row(*buttons)
            return v.ask(
                tr(
                    "Введите сумму зачисления в рублях или сумму к оплате с валютой, например 10 USDT."
                ),
                [key],
                ["deposit"],
                ["profile"],
            )
        if (
            not out
            and text
            and re.fullmatch(r"[0-9]{1,10}(?:[.,][0-9]{1,2})?\s*USDT", text, re.I)
        ):
            cents = int(Decimal(text[:-4].strip().replace(",", ".")) * 100)
            v.request = ["rate", "usdt", cents]
            return v.block(tr("Запрос в xRocket")).back("deposit")
        n = number(
            args[0] if args else text,
            c["wmin"] if out else c["low"],
            min(u.ref, c["wmax"]) if out else c["high"],
        )
        v.request = ["rate", "out" if out else "in", n]
    elif key in ("xwithdraw", "xcreate"):
        n, rate, fee, until, exact = args
        if time() > until:
            return v.block(tr("Курс устарел. Укажите сумму повторно.")).back(
                "withdraw" if key == "xwithdraw" else "xamount"
            )
        if key == "xwithdraw":
            return payout_detail(db, u, withdraw(db, u, n, rate).id)
        v.request = ["invoice", create(db, u, n, rate, fee, exact).id, "create"]
    elif key == "xdetail":
        return detail(db, u, args[0])
    elif key == "xcancel":
        return (
            v.block(tr("Отменить счёт xRocket #{0}?", args[0]))
            .btn(tr("Подтвердить"), "xvoid", args[0], icon="confirm")
            .back("xdetail", args[0], cancel=["deposit"])
        )
    elif key in ("xcheck", "xvoid"):
        item = db[RocketInvoice][args[0]]
        if item.uid != u.id or item.testnet != settings.xrocket_testnet:
            raise ValueError
        v.request = ["invoice", item.id, "check" if key == "xcheck" else "cancel"]
    elif key == "xpcheck":
        if db[Payment][args[0]].uid != u.id:
            raise ValueError
        v.request = ["payout", args[0], "check"]
    elif key in ("xpdetail", "xrevoke"):
        p = db[Payment][args[0]]
        if key == "xrevoke" and p.status == "waiting":
            resolve(db, u, p, "cancel")
        return payout_detail(db, u, p.id)
    else:
        raise ValueError
    return v.block(tr("Запрос в xRocket")).back("profile")
