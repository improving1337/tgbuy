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
    percent="Промокод",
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
# Keys are readable Unicode fallbacks. IDs were checked against the artwork,
# since the pack's own emoji labels can describe a different action.
PREMIUM = {
    "👋": "5994750571041525522",
    "🏠": "5983399041197675256",
    "⬅️": "5877629862306385808",
    "➡️": "5875506366050734240",
    "⬆️": "5875078273775439450",
    "⬇️": "5875008416132370818",
    "👤": "5920344347152224466",
    "👥": "5942877472163892475",
    "👛": "5769403330761593044",
    "📋": "5875462364110787088",
    "📄": "5956561916573782596",
    "🕒": "5778202206922608769",
    "🎛️": "5875431869842985304",
    "🕓": "5776213190387961618",
    "📊": "5931472654660800739",
    "🔄": "5845943483382110702",
    "➕": "5775937998948404844",
    "⚙️": "5877260593903177342",
    "🏷️": "5854776233950188167",
    "🎧": "6007938409857815902",
    "🛒": "5983399041197675256",
    "📦": "5924720918826848520",
    "💵": "5967390100357648692",
    "💰": "5897958754267174109",
    "💳": "5927169041595634481",
    "🔗": "5877465816030515018",
    "🌐": "5879585266426973039",
    "🛠️": "5988023995125993550",
    "🔐": "5879895758202735862",
    "❤️": "5994453058656931434",
    "🌙": "6005928962163742139",
    "⚡": "5843553939672274145",
    "🧾": "5877597667231534929",
    "💎": "5807465992363710697",
    "💠": "5778546023349621090",
    "🏦": "5967548335542767952",
    "🚀": "5936130851635990622",
    "📈": "5994378914636500516",
    "🔀": "5967432491684860012",
    "🎁": "5985472565508838112",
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
}
SYMBOL = dict(
    filters="🎛️",
    levels="📈",
    cart="📋",
    user="👤",
    group="👥",
    info="ℹ️",
    support="🎧",
    wallet="👛",
    withdraw="📤",
    tag="🏷️",
    percent="🎁",
    settings="⚙️",
    history="🕒",
    back="⬅️",
    forward="➡️",
    refresh="🔄",
    confirm="✅",
    cancel="❌",
    item="📄",
    plus="➕",
    stats="📊",
    search="🔎",
    home="🏠",
    edit="✏️",
    delete="🗑",
    warning="⚠️",
    ban="🚫",
    news="📢",
    buy="🛒",
    product="📦",
    receipt="🧾",
    services="🛠️",
    link="🔗",
    share="🔀",
    download="📥",
    pay="💳",
    time="🕓",
    up="⬆️",
    down="⬇️",
    ton="💠",
    sbp="🏦",
    cryptobot="💎",
    xrocket="🚀",
    card="💳",
)
ICONS.update(
    filters="Фильтры",
    levels="Уровни",
    home=tr("Главное меню"),
    edit=tr("Изменение"),
    delete=tr("Удаление"),
    warning=tr("Предупреждение"),
    ban=tr("Запрет"),
    news=tr("Новости"),
    buy="Купить",
    product="Товар",
    receipt="Заказ",
    services="Сервисы",
    link="Ссылка",
    share="Поделиться",
    download="Получить товар",
    pay="Оплатить",
    time="Время",
    up="Выше",
    down="Ниже",
    ton="TON",
    sbp="СБП",
    cryptobot="CryptoBot",
    xrocket="xRocket",
    card="Карта",
)
ALIASES = {
    "💸": "👥",
    "⏳": "🕓",
    "🆘": "🎧",
    "🛍": "📋",
    "✍️": "✏️",
}
for glyph in (*PREMIUM, *ALIASES):
    ALIASES[glyph.removesuffix("\ufe0f")] = ALIASES.get(glyph, glyph)
GLYPHS = sorted(PREMIUM.keys() | ALIASES.keys(), key=len, reverse=True)
BUTTON_PREFIXES = (*GLYPHS, "←")
# Skip literal data, existing entities, and composite emoji (skin tones, ZWJ).
PATTERN = re.compile(
    r"<code\b[^>]*>.*?</code>|<pre\b[^>]*>.*?</pre>|<tg-emoji\b[^>]*>.*?</tg-emoji>|<[^>]+>|"
    r"(?<!\u200d)(?:"
    + "|".join(map(re.escape, GLYPHS))
    + r")\ufe0f?(?![\ufe0e\ufe0f\u200d\U0001f3fb-\U0001f3ff])",
    re.S,
)


def icon_id(key, overrides):
    return overrides.get(key) or PREMIUM[SYMBOL.get(key, "📄")]


def section(title):
    name = title.casefold()
    if name.endswith(" оформлен"):
        return "confirm"
    for words, key in [
        (("ошиб", "недоступ", "не удалось", "не хватает", "недостаточно"), "warning"),
        (("отменён", "отклон"), "cancel"),
        (("сохранен", "платёж создан", "зачислено", "повышен"), "confirm"),
        (("кабинет", "профиль", "пользовател", "покупатель", "ваш статус"), "user"),
        (("уровень", "уровни"), "levels"),
        (("добро пожаловать", "главное меню"), "home"),
        (("статистик", "отчёт", "продажи", "оборот"), "stats"),
        (("новост",), "news"),
        (("проект", "сервис"), "services"),
        (("ссылк",), "link"),
        (("обновить", "проверить оплату"), "refresh"),
        (("история", "журнал"), "history"),
        (("заказ", "счёт", "чек"), "receipt"),
        (("поддерж", "обращен", "вопрос", "faq"), "support"),
        (("измен", "редакт"), "edit"),
        (("фильтр", "сортиров"), "filters"),
        (("настрой", "панель"), "settings"),
        (("реферал", "приглаш"), "group"),
        (("вывод", "выплат"), "withdraw"),
        (("пополн", "баланс", "финанс", "загруз", "партия"), "wallet"),
        (("промокод",), "percent"),
        (("скидк", "цен"), "tag"),
        (("товар", "наличии"), "product"),
        (("каталог", "покупк"), "cart"),
        (("оплат", "платёж"), "pay"),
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
    if not premium:
        return text

    def replace(match):
        glyph = match.group()
        if glyph.startswith("<"):
            return glyph
        symbol = ALIASES[glyph.removesuffix("\ufe0f")]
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
            icon_custom_emoji_id=icon_id(route[1], overrides),
        )
    if key == "product_row":
        # Product names and external links are data, not UI commands.
        key = "product" if route[0] == "card" else "link"
        if not premium:
            return dict(text=label)
        return dict(text=label, icon_custom_emoji_id=icon_id(key, overrides))

    glyph = next((x for x in BUTTON_PREFIXES if label.startswith(x)), None)
    clean = label[len(glyph) :].lstrip() if glyph else label
    if not clean:
        clean = ICONS.get(key, label)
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
    elif route[0] == "home" and key != "back":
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
    symbol = glyph or SYMBOL.get(key, "📄")
    if not premium:
        return dict(text=f"{symbol} {clean}")
    return dict(
        text=clean,
        icon_custom_emoji_id=icon_id(key, overrides),
        style=style,
    )
