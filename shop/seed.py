import asyncio
from datetime import timedelta

from .config import settings
from .db import engine, transaction
from .finance import invoice, settle
from .models import Config, Product, Promo, Review, Unit, User, now
from .orders import complete, draft
from .ui.texts import DEFAULTS, DESCRIPTION, LICENSE


def seed(db):
    if db[Config]:
        return
    db.add(Config, values={**DEFAULTS, "icons": settings.emoji_ids}, seeded=True)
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
    for i, name in enumerate(names):
        p = db.add(
            Product,
            name=name,
            price=[150, 250, 100, 350][i % 4] + 50 * (i // 4),
            description=DESCRIPTION,
            license=LICENSE,
        )
        for _ in range(
            ([15, 32, 8, 16][i] if i < 4 else (0 if i == 23 else i % 10 + 1))
            + max(4 - i, 0)
        ):
            db.add(Unit, pid=p.id)
    parent = db.add(User, id=-10, name="demo_studio")
    for i in range(4):
        u = db.add(User, id=-i - 1, name=f"demo_artist_{i + 1}", parent=parent.id)
        settle(db, u, invoice(db, u, 500), "paid")
        for j in range(4 - i):
            o = draft(db, u, db[Product][j + 1], 1)
            complete(db, u, o)
        db.add(
            Review,
            oid=o.id,
            rating=4 if i == 1 else 5,
            body=[
                "Удобные сетки для первых эскизов.",
                "Хотелось бы больше цветовых вариантов.",
                "Понравилась структура шаблонов.",
                "Хорошая подборка для макетов.",
            ][i],
            status="approved",
        )
    for name, kind, value in [
        ("DEMO100", "bonus", 100),
        ("FIRST10", "percent", 10),
        ("MINUS50", "fixed", 50),
    ]:
        db.add(
            Promo,
            name=name,
            kind=kind,
            value=value,
            expires=now() + timedelta(days=365),
            limit=500,
            personal=1,
            minimum=0,
        )


async def main():
    async with transaction() as db:
        seed(db)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
