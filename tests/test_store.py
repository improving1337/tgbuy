from datetime import timedelta

import pytest

from shop.catalog import catalog, page, units
from shop.controller import interact
from shop.db import Store
from shop.finance import activate, invoice, resolve, settle, withdraw
from shop.keyboards import inline_keyboard, reply_keyboard
from shop.loyalty import DISCOUNTS, REFERRALS, level, percent, tier
from shop.models import Audit, Payment, Product, Promo, Review, Ticket, User
from shop.orders import complete, draft, refund
from shop.seed import seed
from shop.ui.texts import BLOCKED, CLOSED, DENIED, INVALID, STALE


@pytest.fixture
def db():
    s = Store()
    seed(s)
    return s


class Chat:
    def __init__(self, db, uid=1):
        self.db = db
        self.uid = uid

    @property
    def screen(self):
        return self.db[User][self.uid].screen

    def send(self, msg="", cb=None, error=None):
        screen, alert = interact(
            self.db, self.uid, "@tester" + str(self.uid), msg, cb, {1}, "TestBot"
        )
        assert alert == error, (alert, msg, cb, self.screen)
        if error:
            return
        assert len(screen["text"]) <= 4096
        if screen["reply"]:
            reply_keyboard({})
        else:
            inline_keyboard(screen, {})
        return screen["text"]

    def callback(self, label):
        for i, row in enumerate(self.screen["rows"]):
            for j, (name, _, _) in enumerate(row):
                if name.startswith(label):
                    return f"{self.screen['token']}:{i}:{j}"
        raise AssertionError((label, self.screen))

    def click(self, label, error=None):
        return self.send(cb=self.callback(label), error=error)

    def chain(self, *steps):
        for step in steps:
            result = self.send(step[1:]) if step.startswith("!") else self.click(step)
        return result

    def save(self):
        return self.chain("!Тест", "Подтвердить", "Вернуться")


@pytest.mark.parametrize(
    "levels,values,expected",
    [
        (
            DISCOUNTS,
            [0, 999, 1000, 2999, 3000, 4000, 5000],
            [0, 0, 200, 200, 300, 400, 500],
        ),
        (REFERRALS, [0, 999, 1000, 2999, 3000], [500, 500, 750, 750, 1000]),
    ],
)
def test_levels(levels, values, expected):
    assert [level(levels, n)[0][2] for n in values] == expected
    assert level(levels, values[-1])[1] is None
    assert percent(450, 200) == 9 and percent(100, 150) == 2


def test_catalog(db):
    data, _ = catalog(db, {})
    assert len(data) == 23 and data[0].name == "Premium Design Pack"
    assert page(data, -1)[1] == 0 and page(data, 99)[1:] == (2, 3)
    assert page([], 0) == ([], 0, 1)
    assert len(catalog(db, {"stock": False})[0]) == 24
    assert not catalog(db, {"min": 10000})[0]
    for k in range(5):
        items, s = catalog(db, dict(min=150, max=350, sort=k))
        assert all(150 <= p.price <= 350 for p in items)
        if k:
            vals = [[p.price, -p.price, -p.id, -s[p.id]][k - 1] for p in items]
            assert vals == sorted(vals)


def test_nav(db):
    a = Chat(db)
    assert "Добро пожаловать" in a.send("/start")
    assert "Добро пожаловать" not in a.send("/start")
    a.send("Купить товары")
    assert "1 / 3" in a.click("Назад")
    assert "3 / 3" in a.chain("Вперёд", "Вперёд", "Вперёд")
    a.chain("Настройки", "Цена от", "!250", "Цена до")
    a.send("100", error=INVALID)
    a.chain("!300", "Только", "Сортировка", "Сначала деш", "Назад", "Обновить")
    assert db[User][1].filters == {"min": 250, "max": 300, "stock": False, "sort": 1}
    a.chain("Настройки", "Цена от", "Сбросить", "Сбросить настройки", "Назад")
    assert not db[User][1].filters
    a.chain("(15 шт.)", "Купить", "3 шт.")
    a.chain("Изменить", "1 шт.", "Отменить")
    a.chain("Назад", "(15 шт.)", "Купить")
    a.send("-3", error=INVALID)
    assert "Недостаточно" in a.send("10")
    a.chain("Изменить", "!7")
    cb = a.callback("Подтвердить")
    assert "повышен" in a.send(cb=cb)
    a.send(cb=cb, error=STALE)
    assert db[User][1].cash == 200
    a.chain("История", "#", "Поддержка", "!Где заказ?", "Написать", "!Тест", "Закрыть")
    assert db[Ticket][1].status == "closed"
    a.chain(
        "!Профиль",
        "Персональная",
        "Назад",
        "История операций",
        "Фильтр",
        "Покупки",
        "Обновить",
    )
    a.chain("!Отзывы", "Оставить", "#", "5", "!Мой отзыв")
    assert db[Review][5].status == "moderation"
    a.chain("!/admin", "Отзывы", "#5", "Опубликовать")
    a.save()
    assert "Мой отзыв" in a.send("Отзывы")
    a.chain("!Отзывы", "Вперёд", "Назад", "Обновить")


def test_payments(db):
    a = Chat(db)
    for result in ("Ошибка", "Истёк", "Успешная"):
        a.chain("!Профиль", "Пополнить", "xRocket")
        a.send("99", error=INVALID)
        a.chain("1 000", "Проверить", "Перейти", result)
    assert db[User][1].cash == 2250
    a.chain("Назад", "xRocket", "!500", "Отменить счёт", "Назад", "История счетов", "#")
    assert [p.status for p in db.all(Payment)][-4:] == [
        "error",
        "expired",
        "paid",
        "cancel",
    ]
    a.chain("!Профиль", "Ввести", "!DEMO100", "Назад", "Ввести", "!FIRST10")
    assert db[User][1].bonus == 100
    assert "135 ₽" in a.chain("!Купить товары", "(15", "Купить", "1 шт.")
    a.click("Подтвердить")
    a.chain("!Профиль", "Ввести", "!MINUS50")
    assert "100 ₽" in a.chain("!Купить товары", "(14", "Купить", "1 шт.")


def test_ref(db):
    a = Chat(db)
    a.chain(
        "!/start ref_1",
        "!Реферальная программа",
        "Реферальные уровни",
        "Назад",
        "История начислений",
    )
    assert db[User][1].parent is None
    for uid in (2, 3, 4):
        buyer = Chat(db, uid)
        buyer.chain(
            "!/start ref_1",
            "!Купить товары",
            f"({32 - 5 * (uid - 2)} шт.)",
            "Купить",
            "5 шт.",
            "Подтвердить",
        )
    u = db[User][1]
    assert u.ref == 189
    a.chain("!Профиль", "Вывести", "!100", "Подтвердить", "Отменить")
    assert u.ref == 189
    a.chain(
        "!Профиль",
        "Вывести",
        "!100",
        "Подтвердить",
        "!/admin",
        "Заявки",
        "#",
        "В обработке",
    )
    a.save()
    a.click("Выплачена")
    a.save()
    assert u.ref == 89
    a.chain("!Реферальная программа", "Вывести", "Мои заявки", "#")
    a.chain("!/admin", "Заказы", "#", "Оформить возврат")
    a.save()
    assert u.ref == 26
    assert db[User][4].cash == 1250


def test_finance_rules(db):
    u = db.add(User, id=20, name="x", cash=0, ref=500, bonus=500, parent=-10)
    p = db[Product][1]
    o = draft(db, u, p, 4)
    complete(db, u, o)
    assert o.reward == 0
    refund(db, o)
    assert u.ref == 500 and u.bonus == 500
    inv = invoice(db, u, 100)
    inv.date -= timedelta(minutes=16)
    settle(db, u, inv, "paid")
    assert inv.status == "expired" and not u.cash
    for s in ("cancel", "reject", "paid"):
        w = withdraw(db, u, 100)
        resolve(db, u, w, s)
        with pytest.raises(ValueError):
            resolve(db, u, w, s)
    assert u.ref == 400
    assert draft(db, u, p, 500).status == "sold"
    o = draft(db, u, p, 1)
    p.price += 1
    complete(db, u, o)
    assert o.status == "error"
    p.status = "hidden"
    assert draft(db, u, p, 1).status == "sold"


def test_admin(db):
    a = Chat(db)
    a.chain(
        "!/admin",
        "Статистика",
        "Вчера",
        "7 дней",
        "30 дней",
        "Всё время",
        "Сегодня",
        "Назад",
        "Добавить",
        "Создать",
        "!Pack & Co",
        "!123",
        "!+\n+",
        "Добавить ещё",
        "+10",
        "Изменить цену",
        "!124",
        "Подтвердить",
    )
    a.save()
    p = db[Product][25]
    assert len(units(db, p)) == 12 and p.price == 124
    a.chain("Pack", "Скрыть")
    a.save()
    a.click("В каталог")
    a.save()
    for label, s in [
        ("Название", "Pack 2"),
        ("Цена", "200"),
        ("Описание", "Описание"),
        ("Лицензия", "Тест"),
        ("Формат", "SVG"),
        ("Остаток", "5"),
    ]:
        a.chain(label, "!" + s)
        a.save()
    a.click("Архивировать")
    a.save()
    assert p.status == "archive" and len(units(db, p)) == 5
    a.chain("!/admin", "Добавить", "Выбрать", "Premium", "!150", "+25", "Подтвердить")
    a.save()
    assert len(units(db, db[Product][1])) == 40
    a.chain("!/admin", "Добавить", "Создать", "!abc", "!Профиль")
    assert len(db[Product]) == 25
    a.chain("!/admin", "Промокоды", "Создать", "!ART|percent|15|31.12.2099|100|1|0")
    a.save()
    a.chain("ART", "Отключить")
    a.save()
    assert not db[Promo][4].active
    a.chain("Изменить", "!ART2|fixed|12|31.12.2099|100|1|0")
    a.save()
    a.chain(
        "!/admin",
        "Финансы",
        "",
        "История операций",
        "Фильтр",
        "Все операции",
        "К пользователю",
        "Назад",
        "Поиск",
        "!-1",
        "История заказов",
        "#",
        "Назад",
        "К пользователю",
        "Реферальная",
    )
    assert len(db[Audit]) > 10


def test_support_and_access(db):
    a = Chat(db)
    x = Chat(db, 2)
    x.send("/admin", error=DENIED)
    x.chain("!Поддержка", "Другой", "!<test>")
    a.chain("!/admin", "Обращения", "#", "Написать", "!Ответ")
    for state in ["В обработке", "Решено", "Закрыто"]:
        a.click(state)
        a.save()
    assert "Ответ" in x.chain("!Поддержка", "Мои обращения", "#")
    a.chain("!/admin", "Пользователи", "Поиск", "!@tester2", "Изменить", "!-250")
    a.save()
    assert db[User][2].total == 1000
    a.click("Заблокировать")
    a.save()
    x.send("Профиль", error=BLOCKED)
    a.click("Разблокировать")
    a.save()
    a.chain("!/admin", "Настройки", "Техническое", "Включить")
    a.save()
    x.send("Профиль", error=CLOSED)
    a.click("Отключить")
    a.save()
    for k, val in [
        ("Название", "Тест"),
        ("Приветствие", "Привет"),
        ("Демо · Комиссия", "2,5"),
        ("Иконки", "cart=-"),
        ("Уровни скидок", "0:0;100:1;200:2;300:3;400:4"),
        ("Реферальные", "0:5;100:6;200:7"),
        ("Канал", "https://t.me/example"),
    ]:
        a.chain("!/admin", "Настройки", k, "!" + val)
        a.save()
    a.chain("!/admin", "Информация", "FAQ", "!Новые ответы")
    a.save()
    assert "Новые ответы" in x.chain("!Информация", "FAQ")
    for name in [
        "Правила",
        "Инструкция",
        "Рекомендации",
        "Условия",
        "Политика",
        "Связаться",
    ]:
        x.chain("!Информация", name)
    a.chain("!/admin", "Настройки", "Журнал", "Вперёд")


def test_simulation(db):
    a = Chat(db)
    a.chain("!Реферальная программа", "Смоделировать", "Подтвердить")
    assert db[User][1].ref == 105
    a.chain("Вывести", "!100", "Подтвердить")
    assert db[User][1].ref == 5


def test_no_stacking(db):
    u = db.add(User, id=123, name="test", cash=4000)
    p = db[Product][2]
    complete(db, u, draft(db, u, p, 4))
    assert tier(db, u)[0][0] == "Bronze"
    activate(db, u, "first10")
    o = draft(db, u, p, 2)
    assert o.discount == 50
    complete(db, u, o)
    assert draft(db, u, p, 2).discount == 10
    with pytest.raises(ValueError):
        activate(db, u, "first10")


def test_race(db):
    a = Chat(db, 1)
    b = Chat(db, 2)
    for x in [a, b]:
        x.chain("!Купить товары", "(8 шт.)", "Купить", "5 шт.")
    a.click("Подтвердить")
    assert "закончился" in b.click("Подтвердить")
    assert db[User][2].cash == 1250
