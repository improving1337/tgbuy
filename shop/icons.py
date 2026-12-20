import re

from .ui.locale_ru import tr

ICONS = dict(
    cart=tr("Каталог"),
    user=tr("Пользователь"),
    info=tr("Информация"),
    support=tr("Наушники"),
    group=tr("Группа"),
    wallet=tr("Кошелёк"),
    withdraw=tr("Стрелка вывода"),
    tag=tr("Ценник"),
    percent=tr("Процент"),
    settings=tr("Шестерёнка"),
    history=tr("Часы"),
    back=tr("Стрелка влево"),
    forward=tr("Стрелка вправо"),
    refresh=tr("Обновление"),
    confirm=tr("Галочка"),
    cancel=tr("Крестик"),
    item=tr("Документ"),
    plus=tr("Добавление"),
    stats=tr("Диаграмма"),
    search=tr("Поиск"),
)
MENU_ICONS = ["cart", "user", "group", "info", "support"]

# TgAndroidIcons. The character is also Telegram's accessible fallback.
PREMIUM = {
    "👋": "5798587088077066898",
    "🏠": "5967822972931542886",
    "⬅️": "5877536313623711363",
    "➡️": "5877468380125990242",
    "✅": "5985596818912712352",
    "❌": "5985346521103604145",
    "⚠️": "5881702736843511327",
    "ℹ️": "5879785854284599288",
    "❓": "5873121512445187130",
    "🚫": "5872829476143894491",
    "🔎": "5874960879434338403",
    "📥": "5877307202888273539",
    "📤": "5877540355187937244",
    "📢": "5771695636411847302",
    "✏️": "5879841310902324730",
    "🗑": "5841541824803509441",
    "🎨": "5764899533565729469",
    "📋": "5960551395730919906",
    "🎁": "5875180111744995604",
}
SYMBOL = dict(
    cart="📋",
    user="🏠",
    group="📢",
    info="ℹ️",
    support="❓",
    wallet="📥",
    withdraw="📤",
    tag="🎁",
    percent="🎁",
    settings="🎨",
    history="📋",
    back="⬅️",
    forward="➡️",
    refresh="🔎",
    confirm="✅",
    cancel="❌",
    item="📋",
    plus="📥",
    stats="📋",
    search="🔎",
    home="🏠",
    edit="✏️",
    delete="🗑",
    warning="⚠️",
    ban="🚫",
    news="📢",
)
ICONS.update(
    home=tr("Главное меню"),
    edit=tr("Изменение"),
    delete=tr("Удаление"),
    warning=tr("Предупреждение"),
    ban=tr("Запрет"),
    news=tr("Новости"),
)
ALIASES = {"💰": "📥", "💳": "📋", "⏳": "⚠️", "🗑️": "🗑"}
for symbol in PREMIUM:
    ALIASES.setdefault(symbol.removesuffix("\ufe0f"), symbol)
GLYPHS = sorted(PREMIUM.keys() | ALIASES.keys(), key=len, reverse=True)
PATTERN = re.compile(
    r"<code>.*?</code>|<pre>.*?</pre>|<tg-emoji[^>]*>.*?</tg-emoji>|<[^>]+>|"
    + "|".join(map(re.escape, GLYPHS)),
    re.S,
)


def icon_id(key, overrides):
    return overrides.get(key) or PREMIUM[SYMBOL.get(key, "📋")]


def section(title):
    name = title.casefold()
    if name.endswith(" оформлен"):
        return "confirm"
    for words, key in [
        (("ошиб", "недоступ", "не удалось", "не хватает", "недостаточно"), "warning"),
        (("отменён", "отклон"), "cancel"),
        (("сохранен", "платёж создан", "зачислено", "повышен"), "confirm"),
        (("кабинет", "профиль", "добро пожаловать"), "home"),
        (("история", "журнал", "заказ #", "счёт #"), "history"),
        (("поддерж", "обращен", "вопрос", "faq"), "support"),
        (("измен", "редакт"), "edit"),
        (("настрой", "панель", "фильтр", "сортиров"), "settings"),
        (("реферал", "новост", "приглаш"), "group"),
        (("вывод", "выплат"), "withdraw"),
        (("пополн", "баланс", "финанс", "загруз", "партия"), "wallet"),
        (("товар", "каталог", "скидк", "промокод", "покупк"), "cart"),
        (("поиск",), "search"),
        (
            ("информа", "правил", "услови", "лиценз", "инструк", "рекоменд", "описани"),
            "info",
        ),
    ]:
        if any(word in name for word in words):
            return key
    return "item"


def render(text, premium=True):
    def replace(match):
        glyph = match.group()
        if glyph.startswith("<"):
            return glyph
        symbol = ALIASES.get(glyph, glyph)
        if not premium:
            return symbol
        return f'<tg-emoji emoji-id="{PREMIUM[symbol]}">{symbol}</tg-emoji>'

    return PATTERN.sub(replace, text)


def button(label, key, route, overrides, premium):
    if key in ("enabled", "disabled"):
        on = key == "enabled"
        if not premium:
            return dict(text=("🟢 " if on else "🔴 ") + label)
        return dict(
            text=label,
            style="success" if on else "danger",
            icon_custom_emoji_id=icon_id("wallet", overrides),
        )
    if key == "symbol":
        return dict(text=label)
    if key == "product_row":
        return {"text": label}
    glyph = next((x for x in GLYPHS if label.startswith(x)), None)
    clean = label[len(glyph) :].lstrip() if glyph else label
    if not clean:
        clean = label
        glyph = None
    danger = (
        clean.startswith(
            (
                "Удалить",
                "Архивировать",
                "Заблокировать",
                "Отклонить",
                "Закрыть обращение",
            )
        )
        or route[0] == "xvoid"
    )
    if route[0] in ("aapply", "areason") and isinstance(route[1], list):
        action = route[1]
        danger |= (
            action[0] == "product"
            and action[-2:] == ["status", "archive"]
            or action[0] == "user"
            and action[-2:] == ["blocked", True]
        )
    if danger:
        key = "ban" if clean.startswith("Заблок") else "delete"
    elif clean.startswith("Подтвердить"):
        key = "confirm"
    elif route[0] == "home":
        key = "home"
    elif key == "item":
        key = section(clean)
    style = (
        "danger"
        if danger
        else "success"
        if key == "confirm" or clean.startswith(("Подтвердить", "Одобрить"))
        else None
    )
    symbol = ALIASES.get(glyph, glyph) if glyph else SYMBOL.get(key, "📋")
    if not premium:
        return dict(text=f"{symbol} {clean}")
    return dict(
        text=clean,
        icon_custom_emoji_id=PREMIUM[symbol] if glyph else icon_id(key, overrides),
        style=style,
    )
