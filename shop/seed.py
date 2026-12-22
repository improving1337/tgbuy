"""Initialize store settings and retire the original catalog once on upgrade."""

from . import cryptobot
from .config import settings
from .models import Audit, Config, Entry, Order, Payment, Product, Promo, Unit, User
from .ui.texts import DEFAULTS, DESCRIPTION, LICENSE

OLD_DESCRIPTION = "Демонстрационная коллекция авторских макетов для творческих проектов. Выдача архива имитируется."
OLD_LICENSE = "Демо. Только ознакомление в магазине, без права распространения."


def initialize(db):
    if not db[Config]:
        db.add(Config, values={**DEFAULTS, "icons": settings.emoji_ids})
    config = db[Config][1]
    if "payment_order" not in db.cfg:
        c = db.cfg
        config.values = {
            **c,
            "payment_order": ["xrocket", "sbp", "card"],
            "disabled_bank": [],
            "bank_fees": {"sbp": 800, "card": 800},
            "faq": c["faq"].replace(
                "Процент вашего уровня применяется к части покупки приглашённого пользователя, оплаченной основными средствами.",
                "Вознаграждение начисляется с суммы, зачисленной приглашённому пользователю при пополнении, без комиссии платёжной системы.",
            ),
            "privacy": DEFAULTS["privacy"]
            if c["privacy"].startswith(
                (
                    "Для работы магазина сохраняются Telegram ID, никнейм,",
                    "Для работы демо сохраняются Telegram ID, никнейм,",
                )
            )
            and c["privacy"].endswith(
                "Не отправляйте личные документы и реквизиты. По вопросам удаления данных обратитесь в поддержку."
            )
            else c["privacy"],
            "returns": c["returns"].replace(" и отменить начисление пригласившему", ""),
        }
    if "ton" not in db.cfg["payment_order"]:
        config.values = {
            **db.cfg,
            "payment_order": [*db.cfg["payment_order"], "ton"],
            "bank_fees": {**db.cfg["bank_fees"], "ton": 0},
        }
    if "cryptobot" not in db.cfg["payment_order"]:
        config.values = {
            **db.cfg,
            "payment_order": [*db.cfg["payment_order"], "cryptobot"],
            "bank_fees": {**db.cfg["bank_fees"], "cryptobot": 300},
        }
    if "start_links" not in db.cfg:
        config.values = {**db.cfg, "start_links": DEFAULTS["start_links"]}
    links = db.cfg["start_links"]
    original = DEFAULTS["start_links"]["message1"]
    if (
        links.get("message1")
        == original + " Не забудьте оставить отзыв — для нас важна ваша обратная связь."
    ):
        config.values = {**db.cfg, "start_links": {**links, "message1": original}}
    if not db.cfg.get("news"):
        config.values = {**db.cfg, "news": DEFAULTS["news"]}
    if not db.cfg.get("market_greeting"):
        config.values = {
            **db.cfg,
            "market_greeting": True,
            "title": DEFAULTS["title"],
            "welcome": DEFAULTS["welcome"],
        }
    if db.cfg.get("welcome") == "Выберите категорию товаров":
        config.values = {**db.cfg, "welcome": DEFAULTS["welcome"]}
    # The old wallet contained only simulated RUB. Keep its exact snapshot
    # and every original order/entry, but never let test rewards fund payouts.
    if "wallet_version" not in db.cfg:
        for u in db.all(User):
            u.legacy_demo = dict(cash=u.cash, bonus=u.bonus, ref=u.ref, debt=u.debt)
            u.cash = u.bonus = u.ref = u.debt = 0
            u.screen = {}
        for p in db.all(Payment):
            if p.status in ("waiting", "processing"):
                p.status = "cancel"
        for o in db.all(Order):
            if o.status == "pending":
                o.status = "cancel"
        if config.seeded:
            for i, name in enumerate(("DEMO100", "FIRST10", "MINUS50"), 1):
                promo = db[Promo].get(i)
                if (
                    promo
                    and promo.name == name
                    and not any(
                        a.action in ("toggle", "promo")
                        and a.details.get("args", [0])[0] == i
                        for a in db.all(Audit)
                    )
                ):
                    promo.active = False
        config.values = {
            **db.cfg,
            "wallet_version": 1,
            "last_demo_order": max(db[Order], default=0),
            "last_demo_entry": max(db[Entry], default=0),
        }
    if (
        "wallet_testnet" in db.cfg
        and db.cfg["wallet_testnet"] != settings.xrocket_testnet
    ):
        raise SystemExit(
            "Для тестовой и основной сети используйте разные базы данных. Проверьте DATABASE_URL и XROCKET_TESTNET."
        )
    if (
        settings.xrocket_token
        or settings.banka_api_key
        or settings.wallet_address
        or cryptobot.enabled()
    ) and "wallet_testnet" not in db.cfg:
        config.values = {**db.cfg, "wallet_testnet": settings.xrocket_testnet}

    if not db.cfg.get("zip_checkout"):
        updates = {}
        for key, old, new in [
            ("privacy", "Для работы демо", "Для работы магазина"),
            ("returns", "вернуть тестовую сумму", "вернуть сумму покупки"),
        ]:
            if db.cfg.get(key) == DEFAULTS[key].replace(new, old):
                updates[key] = DEFAULTS[key]
        for user in db.all(User):
            user.screen = {}
        for order in db.all(Order):
            if order.status == "pending":
                order.status = "cancel"
        for product in db.all(Product):
            if product.description == OLD_DESCRIPTION:
                product.description = DESCRIPTION
            if product.license == OLD_LICENSE:
                product.license = LICENSE
        config.values = {**db.cfg, **updates, "zip_checkout": True}
    if not config.seeded:
        return
    # Match the original IDs AND contents, skipping stock and product edits.
    names = [
        "Premium Design Pack",
        "Creator Templates",
        "UI Kit Standard",
        "Font Collection",
        "Ocean Gradients",
        "Studio Mockups",
        "Vector Garden",
        "Paper Textures",
        "Grid System",
        "Poster Layouts",
        "Soft Patterns",
        "Mono Shapes",
        "Clay Illustrations",
        "Motion Storyboard",
        "Travel Planner",
        "Brand Guidelines",
        "Editorial Kit",
        "Calendar Grid",
        "Color Studies",
        "Abstract Forms",
        "Photo Frames",
        "Daily Notes",
        "Spring Palette",
        "Winter Palette",
    ]
    edited = {
        a.details["args"][0]
        for a in db.all(Audit)
        if a.action in ("product", "batch") and a.details.get("args")
    }
    for i, name in enumerate(names):
        p = db[Product].get(i + 1)
        if not p or p.id in edited or p.status != "visible":
            continue
        if (p.name, p.price, p.description, p.license, p.format) != (
            name,
            [150, 250, 100, 350][i % 4] + 50 * (i // 4),
            DESCRIPTION,
            LICENSE,
            "ZIP",
        ):
            continue
        original = (
            [15, 32, 8, 16][i] if i < 4 else (0 if i == 23 else i % 10 + 1)
        ) + max(4 - i, 0)
        stock = [x for x in db.all(Unit) if x.pid == p.id]
        if len(stock) == original and not any(x.retired for x in stock):
            p.status = "archive"
    config.seeded = False
