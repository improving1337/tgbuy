from dataclasses import dataclass, field
from html import escape

from ..catalog import catalog, page
from ..icons import GLYPHS, SYMBOL, section
from ..loyalty import percent, tier
from .locale_ru import tr


def e(x):
    return escape(str(x), quote=False)


def rub(n):
    return f"{n:,} ₽".replace(",", " ")


def date(d):
    return d.strftime("%d.%m.%Y")


def pct(b):
    return f"{b / 100:g}%".replace(".", ",")


def on(v):
    return tr("ВКЛ") if v else tr("ВЫКЛ")


def number(s, lo=1, hi=1000000):
    s = str(s).replace(" ", "")
    if len(s) > 12 or not s.isdecimal() or (not lo <= int(s) <= hi):
        raise ValueError
    return int(s)


def b(label, *route, icon="item"):
    return (label, list(route), icon)


@dataclass
class View:
    text: str = ""
    rows: list = field(default_factory=list)
    input: list | None = None
    reply: bool = False
    plain_emoji: bool = False
    request: list | None = None
    checkout_id: int | None = None

    def block(self, title="", **fields):
        lines = []
        if title:
            title = str(title)
            icon = (
                ""
                if title.startswith(tuple(GLYPHS))
                else SYMBOL["home" if self.reply else section(title)] + " "
            )
            lines.append(f"{icon}<b>{e(title)}</b>")
        for i, (k, v) in enumerate(fields.items()):
            tag = (
                "code"
                if "ID" in k
                or k
                in ("Код", "Код_ошибки", "Номер_запроса", "Промокод", "clientPayoutId")
                else "b"
            )
            lines.append(
                ("└" if i == len(fields) - 1 else "├")
                + f" {tr(k.replace('_', ' '))}: <{tag}>{e(v)}</{tag}>"
            )
        self.note("\n".join(lines))
        return self

    def note(self, s):
        self.text += ("\n\n" if self.text else "") + s
        return self

    def row(self, *buttons):
        self.rows.append(list(buttons))
        return self

    def btn(self, label, *args, **kw):
        return self.row(b(label, *args, **kw))

    def back(self, *route, cancel=None):
        buttons = [b(tr("Назад"), *route, icon="back")]
        if cancel:
            buttons.append(b(tr("Отменить"), *cancel, icon="cancel"))
        return self.row(*buttons)

    def ask(self, prompt, route, back, cancel):
        self.input = list(route)
        return self.note(prompt).back(*back, cancel=cancel)

    def paginate(self, items, index, route, render, size=10):
        part, i, n = page(items, index, size)
        self.note(
            tr("Страница <b>{0} / {1}</b>", i + 1, n)
            if part
            else tr("Здесь пока нет записей.")
        )
        for item in part:
            render(item)
        return self.row(
            b(tr("Назад"), *route, max(0, i - 1), icon="back"),
            b(tr("Обновить"), *route, i, icon="refresh"),
            b(tr("Вперёд"), *route, min(n - 1, i + 1), icon="forward"),
        )


def home(db, user, display_name):
    items, _ = catalog(db, {})
    heading = f"⚡ <b>{e(db.cfg['title'])} · Аккаунты"
    if items:
        heading += " от " + rub(min(p.price for p in items))
    v = View(text=heading + "</b>")
    intro = (
        e(db.cfg["welcome"])
        if items
        else "Сейчас нет аккаунтов в наличии. Загляни чуть позже."
    )
    v.note(f"{e(display_name)}, привет! 👋\n{intro}")
    rate = tier(db, user, True)[0][2]
    if rate:
        v.note("💸 <b>Хочешь заработать на следующий аккаунт?</b>")
        v.note(
            f"Пригласи друга по своей ссылке и получай <b>{pct(rate)}</b> с каждого его пополнения."
        )
        v.note(
            f"Друг пополнил баланс на 1 000 ₽ → <b>+{rub(percent(1000, rate))} тебе</b>"
        )
    return (
        v.btn("🛒 Посмотреть список товаров", "catalog", icon="symbol")
        .btn("🚀 Наши сервисы", "services", 0, icon="symbol")
        .btn("💸 Реферальная система", "refs", icon="symbol")
    )
