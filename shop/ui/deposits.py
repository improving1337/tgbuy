import re
from decimal import Decimal
from time import time

from .. import cards, channels, ton
from ..config import settings
from ..deposits import FIAT_METHODS, create, create_fiat, create_ton, invoices
from ..finance import converted, from_usdt, quote, reserve, resolve, withdraw
from ..models import Order, Payment, Product, RocketInvoice, User, now
from ..orders import check
from ..orders import quote as order_quote
from ..xrocket import PENDING, amount
from .base import View, date, e, number, pct, rub
from .buy import resume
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
    return value + (f",{fraction:02d}" if fraction else "") + " ₽"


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


PAY_ICONS = {"sbp": "🏦", "card": "💳", "cryptobot": "💎", "ton": "💠", "xrocket": "🚀"}


def payment_title(method):
    name = (
        mode() if method == "xrocket" and settings.xrocket_testnet else METHOD[method]
    )
    return f"{PAY_ICONS[method]} {name}"


def active_invoice(item, failed):
    method = item.method
    fee = (
        item.fee_kopecks if item.fee_kopecks is not None else (item.fee_rub or 0) * 100
    )
    if method in FIAT_METHODS:
        fee = item.cents - item.rubles * 100
    total = bank_total(item.rubles * 100 + fee)
    charge = usdt(item.cents) if method == "xrocket" else total
    v = View(text=f"{PAY_ICONS[method]} <b>Оплата через {METHOD[method]}</b>")
    if item.testnet:
        v.note("⚠️ Тестовая сеть xRocket")
    v.note(f"Пополнение: {rub(item.rubles)}\nКомиссия: {bank_total(fee)}")
    if method == "xrocket":
        v.note(
            f"Курс: {rate_text(item.rate)}\nИтого к оплате: <b>{charge}</b> (≈ {total})"
        )
    else:
        v.note(f"Итого к оплате: <b>{charge}</b>")
    if method in ("xrocket", "cryptobot"):
        v.note("⏳ Счёт действует 15 минут с момента создания.")
    v.note("Баланс пополнится автоматически.")
    if failed:
        v.note("Не удалось проверить статус. Если уже оплатили, не платите повторно.")
    else:
        v.btn(f"💳 Оплатить {charge}", "url", item.link, icon="symbol")
    v.btn("🔄 Проверить оплату", "xcheck", item.id, icon="symbol")
    return invoice_back(v, item)


def invoice_back(v, item):
    if item.checkout_id:
        return v.back("deposit", item.checkout_id)
    return v.back("deposit")


def fiat_detail(item, failed):
    v = View()
    if item.bank_error:
        v.block(tr("Счёт #{0} не создан", item.id)).note(BANK_ERRORS[item.bank_error])
        v.btn(tr("Поддержка"), "help", icon="support")
        return invoice_back(v, item)
    if item.status == "active":
        return active_invoice(item, failed)
    v.block(
        tr("Счёт на пополнение #{0}", item.id),
        Способ=METHOD[item.method],
        Сумма=rub(item.rubles),
        К_оплате=bank_total(item.cents),
        Статус=STATES[item.status],
    )
    if item.status in ("cancelled", "expired"):
        v.note("Создайте новый счёт для оплаты.")
    if failed:
        v.note(tr("Не удалось проверить статус. Повторите проверку позже."))
    if item.status in PENDING:
        v.btn(tr("Проверить оплату"), "xcheck", item.id, icon="refresh")
    return invoice_back(v, item)


def usdt(cents):
    return amount(cents).replace(".", ",") + " USDT"


def mode():
    return tr("Тестовая сеть xRocket") if settings.xrocket_testnet else "xRocket Pay"


def rate_text(rate):
    return f"1 USDT = {rate.replace('.', ',')} ₽"


def ton_rate(rate):
    return tr("1 GRAM ≈ {0} ₽", f"{Decimal(rate):.2f}".replace(".", ","))


def ton_detail(item, failed):
    expired = now() >= item.date + ton.LIFETIME
    fee = item.fee_kopecks or 0
    v = View(text="💠 <b>Оплата через TON (GRAM)</b>")
    v.note(
        f"Пополнение: {rub(item.rubles)}\nКомиссия: {bank_total(fee)}\nКурс: {ton_rate(item.rate)}"
    )
    v.note(f"Итого к оплате: <code>{ton.grams(item.cents)}</code>")
    if not item.credited_at:
        if not expired:
            v.note(
                tr(
                    "Курс зафиксирован до {0} UTC. Переведите точную сумму без изменений.",
                    (item.date + ton.LIFETIME).strftime("%H:%M:%S"),
                )
            )
            v.note("Баланс пополнится автоматически.")
            v.btn(
                f"💳 Оплатить {ton.grams(item.cents)}", "url", item.link, icon="symbol"
            )
        else:
            v.note(
                tr(
                    "Время оплаты истекло. Если уже оплатили, проверьте статус или обратитесь в поддержку."
                )
            )
        if failed:
            v.note(tr("Не удалось проверить статус. Повторите проверку позже."))
        v.btn(tr("Проверить оплату"), "xcheck", item.id, icon="refresh")
    return invoice_back(v, item)


def detail(db, u, identifier, failed=False, follow=False):
    item = db[RocketInvoice].get(identifier)
    if not item or item.uid != u.id or item.testnet != settings.xrocket_testnet:
        raise ValueError
    if item.credited_at:
        v = View(
            text=f"✅ Зачислено <b>{rub(item.rubles)}</b> · {METHOD[item.method]}\nВаш баланс: <b>{rub(u.total)}</b>"
        )
        order = db[Order].get(item.checkout_id)
        if order and order.uid == u.id and order.status == "short":
            if follow:
                checkout = resume(db, u, order.id)
                checkout.text = v.text + "\n\n" + checkout.text
                return checkout
            v.btn("🛒 Вернуться к покупке", "xresume", item.id, icon="symbol")
        if not follow:
            paid = (
                bank_total(item.cents)
                if item.method in FIAT_METHODS
                else ton.grams(item.cents)
                if item.method == "ton"
                else usdt(item.cents)
            )
            v.note(f"Счёт #{item.id} · {date(item.date)}\nОплачено: {paid}")
            v.btn("История счетов", "xhistory", 0, icon="history")
        return v.btn("В меню", "home", icon="home")
    if item.method == "ton":
        return ton_detail(item, failed)
    if item.method in FIAT_METHODS:
        return fiat_detail(item, failed)
    fee = (
        item.fee_kopecks if item.fee_kopecks is not None else (item.fee_rub or 0) * 100
    )
    gross = bank_total((item.rubles or 0) * 100 + fee)
    if item.status == "active" and item.link and item.rubles and item.rate:
        return active_invoice(item, failed)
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


def preview(db, u, purpose, n, rate, checkout_id=None):
    back = ["withdraw" if purpose == "out" else "xamount"]
    if checkout_id:
        back = ["deposit", checkout_id]
    if purpose == "legacy":
        back = ["axinvoice", n]
    if purpose == "ton":
        back = ["deposit", checkout_id] if checkout_id else ["deposit"]
        if not rate:
            return (
                View()
                .block(tr("Курс TON (GRAM) недоступен"))
                .note(tr("Повторите попытку позже. Баланс не изменён."))
                .back(*back)
            )
        try:
            bill = create_ton(db, u, n, rate)
            bill.checkout_id = checkout_id
        except ValueError:
            return (
                View()
                .block(tr("Не удалось создать счёт TON (GRAM)"))
                .note(tr("Минимум — 0,1 GRAM. Проверьте сумму и открытые счета."))
                .btn(tr("История счетов"), "xhistory", 0)
                .back(*back)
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
            bill.checkout_id = checkout_id
        except ValueError:
            return (
                View()
                .block(tr("Проверьте лимиты и открытые счета"))
                .btn(tr("История счетов"), "xhistory", 0)
                .back(*back)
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


def top_up(db, u, key, args, text):
    c = db.cfg
    # Keep old xamount/xbank buttons usable after the update.
    oid = args[0] if key == "deposit" and args else args[1] if key == "xfund" else None
    order = db[Order].get(oid)
    if oid is not None and (not order or order.uid != u.id or order.status != "short"):
        return View(text="Заказ уже закрыт. Проверьте покупки в профиле.").back(
            "profile"
        )
    v = View(checkout_id=oid)
    missing = 0
    if order:
        missing = order.amount - u.total
        product = db[Product][order.pid]
        changed = any(
            getattr(order, field) != value
            for field, value in order_quote(db, u, product, order.qty).items()
        )
        if changed or missing <= 0 or check(db, u, product, order) == "sold":
            return resume(db, u, order.id)
    if key == "deposit":
        v.note("💳 <b>Пополнение баланса</b>")
        v.note(f"Ваш баланс: <b>{rub(u.total)}</b>")
        if order:
            n = min(max(missing, c["low"]), c["high"])
            v.note(f"Пополнение для покупки: <b>{rub(n)}</b>")
        methods = channels.available_methods(c)
        if methods:
            v.note("Выберите способ оплаты")
        for method in methods:
            fee = channels.fee(c, method)
            label = pct(fee) if fee else "без комиссии"
            path = ["xfund", method, oid]
            if order:
                path.append(n)
            v.btn(f"{payment_title(method)} · {label}", *path, icon="symbol")
        if not methods:
            v.note("Сейчас пополнение недоступно.").btn(
                "Поддержка", "help", icon="support"
            )
        if order:
            return v.back("card", order.pid, 0)
        return v.back("profile")

    method = "xrocket" if key == "xamount" else args[0]
    back = ["deposit", oid] if order else ["deposit"]
    if not channels.enabled(c, method):
        return v.note("Этот способ сейчас недоступен. Выберите другой.").back(*back)
    low = c["low"]
    high = c["high"] if method in ("ton", "xrocket") else channels.limit(c, method)
    if high < low:
        return v.note("Для этой суммы выберите другой способ оплаты.").back(*back)
    if key == "xamount" and args:
        text = str(args[0])
    elif key == "xbank" and len(args) > 1:
        text = str(args[1])
    elif key == "xfund" and len(args) > 2:
        text = str(args[2])
    if (
        text
        and method == "xrocket"
        and re.fullmatch(r"[0-9]{1,10}(?:[.,][0-9]{1,2})?\s*USDT", text, re.IGNORECASE)
    ):
        cents = int(Decimal(text[:-4].strip().replace(",", ".")) * 100)
        v.request = ["rate", "usdt", cents]
        return v
    try:
        raw = re.sub(
            r"\s*(?:₽|р\.?|руб\.?)$", "", (text or "").strip(), flags=re.IGNORECASE
        )
        n = number(raw, low, high)
    except ValueError:
        v.note(
            f"<b>{payment_title(method)}</b> · комиссия {pct(channels.fee(c, method))}"
        )
        if text is not None:
            v.note("Не получилось принять сумму. Попробуйте ещё раз.")
        example = min(max(50, low), high)
        v.note(
            f"✍️ <b>Напишите любую сумму в чат</b>\n"
            f"От {rub(low)} до {rub(high)}, целыми рублями.\n"
            f"Например, отправьте <b>{example}</b>, чтобы пополнить баланс на {rub(example)}."
        )
        if method == "xrocket":
            v.note("Можно также указать сумму к оплате в USDT, например 10 USDT.")
        if method == "ton":
            v.note("Минимальный перевод — 0,1 GRAM. Курс фиксируется на 30 минут.")
        if order:
            suggested = min(max(missing, low), high)
            v.btn(
                f"Пополнить на {rub(suggested)}",
                "xfund",
                method,
                oid,
                suggested,
                icon="wallet",
            )
        v.input = ["xfund", method, oid]
        return v.back(*back)
    if order and len(args) > 2 and n != min(max(missing, low), high):
        return top_up(db, u, "deposit", [oid], None)
    if method in ("ton", "xrocket"):
        v.request = ["rate", "ton" if method == "ton" else "in", n]
        return v
    try:
        bill = create_fiat(db, u, n, method)
    except ValueError:
        return (
            v.note(
                "Слишком много открытых счетов. Проверьте историю или попробуйте позже."
            )
            .btn("История счетов", "xhistory", 0)
            .back(*back)
        )
    bill.checkout_id = oid
    v.request = ["invoice", bill.id, "create"]
    return v.note("Создаём счёт").back(*back)


def deposits(db, u, key, args, text):
    v = View()
    if key in ("withdraw", "xchoose", "xcard", "xcardconfirm", "xtonconfirm"):
        return withdrawal(db, u, key, args, text)
    if key in ("deposit", "xfund", "xbank", "xamount"):
        return top_up(db, u, key, args, text)
    if key == "xresume":
        item = db[RocketInvoice].get(args[0])
        if not item or item.uid != u.id or not item.credited_at:
            raise ValueError
        order = db[Order].get(item.checkout_id)
        if not order or order.uid != u.id or order.status != "short":
            raise ValueError
        return detail(db, u, args[0], follow=True)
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
    if key in ("xwithdraw", "xcreate"):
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
