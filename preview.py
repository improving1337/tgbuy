"""Static overview rendered from the bot's own screens."""

from html import escape
from pathlib import Path

from shop.controller import interact
from shop.db import Store
from shop.seed import seed
from shop.ui.texts import MENU

db = Store()
seed(db)
screen = None


def visit(*steps):
    global screen
    for step in steps:
        cb = None
        if step not in MENU and not step.startswith("/"):
            i, j = next(
                (i, j)
                for i, row in enumerate(screen["rows"])
                for j, item in enumerate(row)
                if item[0].startswith(step)
            )
            cb = f"{screen['token']}:{i}:{j}"
        screen, error = interact(
            db, 654321, "@demo_creator", step, cb, {654321}, "KonturDemoBot"
        )
        assert not error
    rows = screen["rows"]
    if screen["reply"]:
        labels = list(MENU)
        rows = [[(x,) for x in labels[i : i + 2]] for i in range(0, 6, 2)]
    kb = "".join(
        "<div>" + "".join(f"<span>{escape(x[0])}</span>" for x in row) + "</div>"
        for row in rows
    )
    return "<article><section>" + screen["text"] + "</section>" + kb + "</article>"


groups = [
    (
        "Покупка",
        [
            visit("/start"),
            visit("Купить товары"),
            visit("(15 шт.)"),
            visit("Купить товар", "3 шт."),
            visit("Подтвердить"),
            visit("Отзывы"),
        ],
    ),
    (
        "Кабинет",
        [
            visit("Профиль"),
            visit("Пополнить", "xRocket", "1 000"),
            visit("Реферальная программа"),
            visit("Профиль", "Персональная"),
            visit("Купить товары", "Настройки"),
            visit("Поддержка"),
        ],
    ),
    (
        "Управление",
        [
            visit("/admin"),
            visit("Статистика"),
            visit("/admin", "Товары", "Вперёд", "Вперёд", "Premium Design"),
            visit("/admin", "Пользователи", "@demo_creator"),
            visit("/admin", "Промокоды", "FIRST10"),
            visit("/admin", "Настройки"),
        ],
    ),
]
html = """<!DOCTYPE html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Контур · Обзор экранов</title><style>
*{box-sizing:border-box}body{font:15px/1.5 system-ui,sans-serif;color:#142e37;background:#f5f7f6;margin:auto;max-width:1320px;padding:28px 3vw}
header{background:#113b43;border-radius:24px;padding:32px;color:white}small{color:#9ddfd6;letter-spacing:2px}h1{font-size:clamp(34px,6vw,66px);margin:10px 0;line-height:1}h2{font-size:25px;margin:38px 0 12px}
a{color:#cff6ea;margin-right:20px}main{display:grid;align-items:start;gap:18px;grid-template-columns:repeat(auto-fit,minmax(min(344px,100%),1fr))}
article{border-radius:20px;background:#d6e7e4;padding:14px;min-width:0}section{background:white;border-radius:14px 14px 14px 3px;padding:15px;white-space:pre-wrap;overflow-wrap:anywhere;margin-bottom:7px}section b:first-child{font-size:17px;color:#075f61}
div{display:flex;gap:4px;margin-top:4px}span{flex:1;display:grid;place-items:center;text-align:center;font-size:13px;font-weight:600;background:#39636b;color:white;border-radius:8px;min-height:38px;padding:6px 3px}
</style><header><small>TELEGRAM · ДЕМО</small><h1>Контур</h1><p>Статический обзор экранов бота. Кнопки показаны без Premium Emoji. Вид сообщений в Telegram зависит от темы и устройства.</p>"""
html += (
    "".join(f'<a href="#s{i}">{label}</a>' for i, (label, _) in enumerate(groups))
    + "</header>"
)
for i, (label, items) in enumerate(groups):
    html += f'<h2 id="s{i}">{label}</h2><main>' + "".join(items) + "</main>"
Path("preview.html").write_text(html + "</html>", encoding="utf-8")
