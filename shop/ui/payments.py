from .. import channels
from ..admin import rate
from ..models import Audit, Config
from .base import View, b
from .locale_ru import tr

METHOD = {
    "sbp": tr("СБП"),
    "card": tr("Карта"),
    "xrocket": "xRocket",
    "cryptobot": "CryptoBot",
    "ton": "TON (GRAM)",
}
PAYOUT = {"card": tr("Карта РФ"), "xrocket": "xRocket", "ton": "TON (GRAM)"}


def systems(db, user, key, args, text):
    c = db.cfg
    order = list(c["payment_order"])
    v = View()
    if args:
        method = args[0]
        if method not in order:
            raise ValueError
        change = {}
        value = None
        if key == "asysfee":
            if text is None:
                return v.block(
                    METHOD[method], Комиссия=f"{channels.fee(c, method) / 100:g}%"
                ).ask(
                    tr("Введите комиссию в процентах, например 1,5."),
                    [key, method],
                    ["asystems"],
                    ["asettings"],
                )
            value = rate(text)
            if method == "xrocket":
                change["fee"] = value
            else:
                change["bank_fees"] = {**c["bank_fees"], method: value}
        elif key == "asysmove":
            i = order.index(method)
            j = i + args[1]
            if 0 <= j < len(order):
                order[i], order[j] = order[j], order[i]
                change["payment_order"] = order
                value = j + 1
        elif key == "asystoggle":
            value = not channels.configured(c, method)
            if method == "xrocket":
                change["rocket"] = value
            else:
                change["disabled_bank"] = sorted(set(c["disabled_bank"]) ^ {method})
        else:
            raise ValueError
        if change:
            db[Config][1].values = {**c, **change}
            db.add(
                Audit,
                uid=user.id,
                action="system",
                details={"args": [METHOD[method], key, value]},
                reason=tr("Настройка платёжной системы"),
            )
            c = db.cfg
    v.block(tr("Платёжные системы")).note(
        tr(
            "Нажмите на способ, чтобы включить или выключить его. Стрелки меняют порядок, карандаш — комиссию пополнения."
        )
    )
    for m in order:
        active = channels.enabled(c, m)
        v.row(
            b(
                f"{METHOD[m]} [{channels.fee(c, m) / 100:g}%]",
                "asystoggle",
                m,
                icon="enabled" if active else "disabled",
            ),
            b("⬆️", "asysmove", m, -1, icon="symbol"),
            b("⬇️", "asysmove", m, 1, icon="symbol"),
            b("✏️", "asysfee", m, icon="symbol"),
        )
    missing = [
        METHOD[m]
        for m in order
        if channels.configured(c, m) and not channels.connected(m)
    ]
    if "TON (GRAM)" in missing:
        v.note(
            tr("Для TON (GRAM) укажите публичный адрес основной сети в WALLET_ADDRESS.")
        )
        missing.remove("TON (GRAM)")
    if missing:
        v.note(
            tr(
                "Включены, но нет подключения: {0}. Проверьте ключи в .env и режим сети.",
                ", ".join(missing),
            )
        )
    return v.note(
        tr(
            "СБП и карта используют общий остаток. Для вывода на карту включите «Карта»."
        )
    ).back("asettings")
