from dataclasses import dataclass, field
from html import escape

from ..catalog import page
from ..config import settings
from .locale_ru import tr
from .texts import DEMO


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
    request: list | None = None

    def block(self, title="", **fields):
        lines = [f"<b>{e(title)}</b>"] if title else []
        for i, (k, v) in enumerate(fields.items()):
            lines.append(
                ("└" if i == len(fields) - 1 else "├")
                + f" {tr(k.replace('_', ' '))}: <b>{e(v)}</b>"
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


def home(db, new=False):
    c = db.cfg
    v = View(reply=True).block((tr("Добро пожаловать в ") if new else "") + c["title"])
    if new:
        v.note(e(c["welcome"]))
    return v.note(
        tr(
            "Каталог демонстрационный. Пополнения и выплаты через xRocket реальные. Учёт в рублях."
        )
        if settings.xrocket_token and not settings.xrocket_testnet
        else DEMO
    ).note(tr("Выберите раздел."))
