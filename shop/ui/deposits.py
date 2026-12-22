import re
from decimal import Decimal
from time import time

from .. import cards, channels, ton
from ..config import settings
from ..deposits import FIAT_METHODS, create, create_fiat, create_ton, invoices
from ..finance import converted, from_usdt, quote, reserve, resolve, withdraw
from ..models import Payment, RocketInvoice, User, now
from ..xrocket import PENDING, amount
from .base import View, b, date, e, number, pct, rub
from .locale_ru import tr
from .payments import METHOD, PAYOUT
from .texts import WITHDRAW

STATES = {
    "creating": tr("Ожидает ответа платёжной системы"),
    "active": tr("Ожидает оплаты"),
    "paid": tr("Оплачен"),
    "partially_paid": tr("Частичная оплата"),
    "expired": tr("Истёк срок действия"),
    "cancelled": tr("Отменён"),
}


def reward_message(buyer, bill, rate, reward):
    return tr(
        "💰 <b>Реферальная комиссия!</b>\n\nВаш реферал <b>{0}</b> пополнил баланс на {1}\n\n🎁 Ваша комиссия ({2}): {3}\nℹ️ Способ пополнения: {4}\n\n💎 Средства зачислены на ваш баланс и доступны для вывода",
        e(buyer.display_name or buyer.name),
        rub(bill.rubles),
        pct(rate),
        rub(reward),
        METHOD[bill.method],
    )


def bank_total(cents):
    whole, fraction = divmod(cents, 100)
    value = f"{whole:,}".replace(",", " ")
    return value + (f".{fraction:02d}" if fraction else "") + " ₽"


def reminder(bill):
    if bill.method == "ton":
        return tr(
            "Срок счёта TON (GRAM) истёк.\n\nСумма: <b>{0}</b>\nЕсли вы отправили перевод, проверьте историю счетов или напишите в поддержку. Не платите повторно.",
            rub(bill.rubles),
        )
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


def fiat_detail(u, item, failed):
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
        if item.fee_kopecks is None and item.cents != item.rubles * 100:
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


def ton_rate(rate):
    return tr("1 GRAM ≈ {0} ₽", f"{Decimal(rate):.2f}".replace(".", ","))


def ton_detail(item, failed):
    expired = now() >= item.date + ton.LIFETIME
    v = View().block(
        tr("Счёт TON (GRAM) #{0}", item.id),
        Курс=ton_rate(item.rate),
        **(
            {"Зачислено": rub(item.rubles)}
            if item.credited_at
            else {"На баланс": rub(item.rubles)}
        ),
        Статус=STATES[item.status],
    )
    v.note(
        tr("Сумма перевода: <code>{0}</code> GRAM", ton.grams(item.cents).split()[0])
    )
    if not item.credited_at:
        if not expired:
            v.note(
                tr(
                    "Курс зафиксирован до {0} UTC. Переведите точную сумму без изменений.",
                    (item.date + ton.LIFETIME).strftime("%H:%M:%S"),
                )
            )
            v.btn(tr("Оплатить"), "url", item.link, icon="wallet")
        else:
            v.note(
                tr(
                    "Время оплаты истекло. Если уже оплатили, проверьте статус или обратитесь в поддержку."
                )
            )
        if failed:
            v.note(tr("Не удалось проверить статус. Повторите проверку позже."))
        v.btn(tr("Проверить оплату"), "xcheck", item.id, icon="refresh")
    return v.btn(tr("История счетов"), "xhistory", 0, icon="history").btn(
        tr("В меню"), "home", icon="back"
    )


def detail(db, u, identifier, failed=False):
    item = db[RocketInvoice][identifier]
    if item.uid != u.id or item.testnet != settings.xrocket_testnet:
        raise ValueError
    if item.method == "ton":
        return ton_detail(item, failed)
    if item.method in FIAT_METHODS:
        return fiat_detail(u, item, failed)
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
        Способ_вывода=PAYOUT[p.method],
        **({"Карта": "•••• " + p.last_four} if p.last_four else {}),
        Сумма=rub(p.amount),
        **(dict(Курс=rate_text(p.rate), К_выплате=usdt(p.cents)) if p.rate else {}),
        Дата=date(p.date),
        Статус=WITHDRAW[p.status],
    )
    if p.method == "ton":
        if admin:
            v.block(
                tr("Ручная выплата"),
                Никнейм=p.recipient or "—",
                **({"Администратор": p.operator} if p.operator else {}),
            )
            v.note(tr("Сверьте Telegram ID получателя. Бот не отправляет средства."))
            if p.status == "waiting":
                if channels.enabled(db.cfg, "ton") and not db[User][p.uid].blocked:
                    v.btn(
                        tr("Взять в работу"),
                        "areason",
                        ["manual", p.id, "processing"],
                        ["apayment", p.id],
                        icon="confirm",
                    )
            if p.status == "processing" and p.operator == u.id:
                v.btn(
                    tr("Я отправил"),
                    "areason",
                    ["manual", p.id, "paid"],
                    ["apayment", p.id],
                    icon="confirm",
                )
            if p.status == "waiting" or p.status == "processing" and p.operator == u.id:
                v.btn(
                    tr("Отклонить"),
                    "areason",
                    ["manual", p.id, "reject"],
                    ["apayment", p.id],
                    icon="cancel",
                )
        elif p.status == "waiting":
            v.btn(tr("Отменить заявку"), "xrevoke", pid, icon="cancel")
        return v.back("apayments" if admin else "xrequests", 0)
    if not p.reference:
        v.note(tr("Архивная заявка."))
    else:
        if admin:
            v.block(
                tr("Сверка выплаты"),
                Номер_запроса=p.reference,
                ID_выплаты=p.provider_id or "—",
            )
        if failed:
            v.note(
                tr(
                    "Статус не подтверждён. Сумма остаётся в резерве до ответа платёжной системы."
                )
            )
        if p.status == "sending":
            v.btn(
                tr("Проверить выплату"),
                "apcheck" if admin else "xpcheck",
                pid,
                icon="refresh",
            )
        if admin and p.status in ("waiting", "processing"):
            if channels.enabled(db.cfg, p.method):
                v.btn(
                    tr("Выплатить через xRocket")
                    if p.method == "xrocket"
                    else tr("Выплатить на карту РФ"),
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
    if purpose == "ton":
        if not rate:
            return (
                View()
                .block(tr("Курс TON (GRAM) недоступен"))
                .note(tr("Повторите попытку позже. Баланс не изменён."))
                .back("deposit")
            )
        try:
            bill = create_ton(db, u, n, rate)
        except ValueError:
            return (
                View()
                .block(tr("Не удалось создать счёт TON (GRAM)"))
                .note(tr("Минимум — 0,1 GRAM. Проверьте сумму и открытые счета."))
                .btn(tr("История счетов"), "xhistory", 0)
                .back("deposit")
            )
        return ton_detail(bill, False)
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
    return confirm_withdraw(
        u, n, "xrocket", ["xwithdraw", n, rate, fee, until, exact], usdt(cents)
    )


def confirm_withdraw(u, n, method, action, detail):
    v = View().block(
        tr("Подтверждение заявки на вывод"),
        Сумма_вывода=rub(n),
        Способ_вывода=PAYOUT[method],
        Остаток_баланса=rub(u.ref - n),
    )
    if method == "ton":
        v.note(
            tr(
                "Выплату отправит администратор вручную. Для связи он увидит ваш никнейм и Telegram ID."
            )
        )
    elif method == "xrocket":
        v.note(
            tr(
                "Средства поступят на ваш счёт в @xRocket. Подтвердите вывод {0}.",
                detail,
            )
        )
    else:
        v.note(tr("Подтвердите вывод на карту •••• {0}.", detail))
    return v.btn(tr("Подтвердить"), *action, icon="confirm").btn(
        tr("Отменить"), "profile", icon="cancel"
    )


def withdrawal(db, u, key, args, text):
    c = db.cfg
    v = View()
    amounts = {m: value for m, value in channels.balances(c, u).items() if value > 0}
    if key == "withdraw" and text is None:
        v.block(
            tr("Вывод средств"),
            Доступно_для_вывода=rub(sum(amounts.values())),
            Минимум=rub(c["wmin"]),
            Максимум=rub(c["wmax"]),
            В_обработке=rub(reserve(db, u)),
        ).btn(tr("Мои заявки"), "xrequests", 0, icon="history")
        if not amounts:
            return v.note(tr("Нет доступных средств для вывода.")).back("profile")
        return v.ask(
            tr("Введите сумму в рублях:"), ["withdraw"], ["profile"], ["profile"]
        )
    n = number(text if key == "withdraw" else args[0], c["wmin"], c["wmax"])
    if not amounts or n > max(amounts.values()):
        return (
            v.block(tr("Недостаточно средств по одному способу"))
            .note(tr("Оформите отдельную заявку для каждого способа."))
            .note(
                "\n".join(f"{PAYOUT[m]} · {rub(value)}" for m, value in amounts.items())
            )
            .back("withdraw", cancel=["profile"])
        )
    if (key == "withdraw" or key == "xchoose" and len(args) == 1) and len(amounts) > 1:
        labels = {
            "xrocket": tr("Доступно для вывода xRocket"),
            "card": tr("Доступно для вывода карта РФ"),
            "ton": tr("Доступно для вывода TON (GRAM)"),
        }
        v.block(
            tr("Выберите способ выплаты"),
            **{labels[m]: rub(value) for m, value in amounts.items()},
        )
        for m, value in amounts.items():
            if value >= n:
                v.btn(PAYOUT[m], "xchoose", n, m, icon="withdraw")
        return v.back("withdraw", cancel=["profile"])
    method = args[1] if len(args) > 1 else next(iter(amounts))
    if n > amounts.get(method, 0):
        raise ValueError
    if method == "ton":
        if key == "xtonconfirm":
            p = withdraw(db, u, n, None, "ton")
            v = payout_detail(db, u, p.id)
            v.request = ["ton_notice", p.id, None]
            return v
        return confirm_withdraw(u, n, "ton", ["xtonconfirm", n, "ton"], None)
    if method == "xrocket":
        v.request = ["rate", "out", n]
        return v
    if key == "xcardconfirm":
        return payout_detail(
            db, u, withdraw(db, u, n, None, "card", args[2], args[3]).id
        )
    if text is None or key != "xcard":
        return v.block(tr("Вывод на карту РФ"), Сумма=rub(n)).ask(
            tr(
                "Введите только номер карты. Не отправляйте срок действия, CVV, PIN или коды. Чат с ботом без сквозного шифрования. Бот попытается удалить сообщение и передаст номер в Banka Bot после одобрения заявки."
            ),
            ["xcard", n, "card"],
            ["xchoose", n] if len(amounts) > 1 else ["withdraw"],
            ["profile"],
        )
    try:
        token, last = cards.seal(text, u.id, n)
    except ValueError:
        return v.block(tr("Проверьте номер карты")).ask(
            tr("Введите номер карты без других реквизитов."),
            ["xcard", n, "card"],
            ["withdraw"],
            ["profile"],
        )
    return confirm_withdraw(
        u, n, "card", ["xcardconfirm", n, "card", token, last], last
    )


def deposits(db, u, key, args, text):
    v = View()
    c = db.cfg
    if key in ("withdraw", "xchoose", "xcard", "xcardconfirm", "xtonconfirm"):
        return withdrawal(db, u, key, args, text)
    if key == "deposit":
        v.block(tr("Пополнение баланса")).note(
            tr("Текущий баланс: <b>{0}</b>", rub(u.total))
        )
        methods = channels.available_methods(c)
        if methods:
            v.note(
                tr("Чтобы пополнить баланс, выберите способ оплаты из вариантов ниже.")
            )
        for m in methods:
            name = mode() if m == "xrocket" and settings.xrocket_testnet else METHOD[m]
            route = ["xamount"] if m == "xrocket" else ["xbank", m]
            v.btn(f"{name} [{channels.fee(c, m) / 100:g}%]", *route, icon="wallet")
        if not v.rows:
            v.note(tr("Способы пополнения временно недоступны.")).btn(
                tr("Связаться с поддержкой"), "help", icon="support"
            )
        return v.btn(tr("Отмена"), "profile", icon="cancel")
    if key == "xbank":
        method, *choice = args
        if method not in (*FIAT_METHODS, "ton") or not channels.enabled(c, method):
            return v.block(tr("Способы пополнения временно недоступны.")).back(
                "deposit"
            )
        low, high = (
            c["low"],
            c["high"] if method == "ton" else channels.limit(c, method),
        )
        if not choice and text is None:
            v.block(
                tr("Пополнение через {0}", METHOD[method]),
                Комиссия=pct(channels.fee(c, method)),
                Минимум=rub(low),
                Максимум=rub(high),
            )
            if method == "ton":
                v.note(tr("Минимум — 0,1 GRAM. Курс фиксируется на 30 минут."))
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
        if method == "ton":
            v.request = ["rate", "ton", n]
            return v
        try:
            bill = create_fiat(db, u, n, method)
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
    if key == "xamount":
        if not available(db):
            return v.note(tr("Операции через xRocket временно недоступны.")).back(
                "profile"
            )
        if not args and text is None:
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
        if text and re.fullmatch(r"[0-9]{1,10}(?:[.,][0-9]{1,2})?\s*USDT", text, re.I):
            cents = int(Decimal(text[:-4].strip().replace(",", ".")) * 100)
            v.request = ["rate", "usdt", cents]
            return v.block(tr("Запрос в xRocket")).back("deposit")
        n = number(
            args[0] if args else text,
            c["low"],
            c["high"],
        )
        v.request = ["rate", "in", n]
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
    return v.block(
        tr("Проверка выплаты") if key == "xpcheck" else tr("Запрос в платёжную систему")
    ).back("profile")
