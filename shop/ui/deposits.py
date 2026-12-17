from ..config import settings
from ..deposits import balance, create, invoices
from ..models import RocketInvoice
from ..xrocket import PENDING, amount, parse_amount
from .base import View, b, date
from .locale_ru import tr

STATES = {
    "creating": tr("Ожидает ответа xRocket"),
    "active": tr("Ожидает оплаты"),
    "paid": tr("Оплачен"),
    "partially_paid": tr("Частичная оплата"),
    "expired": tr("Истёк срок действия"),
    "cancelled": tr("Отменён"),
}


def usdt(cents):
    return amount(cents).replace(".", ",") + " USDT"


def mode():
    return (
        tr("Тестовая сеть xRocket")
        if settings.xrocket_testnet
        else tr("Реальные средства · xRocket Pay")
    )


def notice():
    return tr(
        "Средства поступят владельцу приложения xRocket. Баланс USDT учитывается отдельно. Покупки, вывод и автоматический возврат USDT в этом боте недоступны."
    )


def detail(store, user, identifier, failed=False):
    item = store[RocketInvoice][identifier]
    if item.uid != user.id or item.testnet != settings.xrocket_testnet:
        raise ValueError
    v = View().block(
        tr("Счёт xRocket #{0}", item.id),
        Сумма=usdt(item.cents),
        Дата=date(item.date),
        Статус=STATES[item.status],
    )
    v.note(mode())
    if failed:
        v.note(
            tr(
                "Не удалось получить подтверждение xRocket. Проверьте этот счёт позднее. Не оплачивайте повторно."
            )
        )
    elif item.status == "active" and item.link:
        v.note(notice()).btn(tr("Перейти к оплате"), "url", item.link, icon="wallet")
    elif item.status == "paid":
        v.block(tr("Зачислено"), Баланс_USDT=usdt(balance(store, user)))
    if item.status in PENDING and settings.xrocket_token:
        v.btn(tr("Проверить оплату"), "xcheck", identifier, icon="refresh")
        if item.status == "active":
            v.btn(tr("Отменить счёт"), "xcancel", identifier, icon="cancel")
    return v.back("xhome")


def deposits(store, user, key, args, text):
    v = View()
    if key == "xhome":
        v.block(mode(), Баланс_USDT=usdt(balance(store, user))).note(notice())
        if settings.xrocket_token and store.cfg["rocket"]:
            v.btn(tr("Пополнить USDT"), "xamount", icon="wallet")
        v.btn(tr("История счетов"), "xhistory", 0, icon="history")
        return v.back("profile")
    if key == "xhistory":
        v.block(tr("Счета xRocket · USDT"))
        v.paginate(
            invoices(store, user),
            args[0],
            ["xhistory"],
            lambda x: v.btn(
                f"#{x.id} · {usdt(x.cents)} · {STATES[x.status]}", "xdetail", x.id
            ),
        )
        return v.btn(tr("К балансу USDT"), "xhome", icon="back")
    if key == "xamount":
        if not args and text is None:
            v.block(mode()).row(
                *(b(usdt(n), "xamount", n, icon="wallet") for n in (500, 1000, 2500))
            )
            return v.ask(
                tr("Введите от 1 до 1 000 USDT, до двух знаков после запятой."),
                ["xamount"],
                ["xhome"],
                ["profile"],
            )
        cents = args[0] if args else parse_amount(text)
        v.block(mode(), Сумма=usdt(cents)).note(notice())
        return v.btn(tr("Создать счёт"), "xcreate", cents, icon="confirm").back(
            "xamount", cancel=["xhome"]
        )
    if key == "xdetail":
        return detail(store, user, args[0])
    if key == "xcancel":
        return (
            v.block(tr("Отменить счёт xRocket #{0}?", args[0]))
            .btn(tr("Подтвердить"), "xvoid", args[0], icon="confirm")
            .back("xdetail", args[0], cancel=["xhome"])
        )
    action = {"xcreate": "create", "xcheck": "check", "xvoid": "cancel"}[key]
    item = (
        create(store, user, args[0])
        if key == "xcreate"
        else store[RocketInvoice][args[0]]
    )
    if item.uid != user.id or item.testnet != settings.xrocket_testnet:
        raise ValueError
    v.request = [item.id, action]
    return v.block(tr("Запрос в xRocket")).back("xhome")
