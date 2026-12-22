from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from .icons import MENU_ICONS, button
from .ui.locale_ru import tr
from .ui.texts import MENU


def reply_keyboard(icons, premium=True):
    buttons = [
        KeyboardButton(**button(label, key, [MENU[label]], icons, premium))
        for label, key in zip(MENU, MENU_ICONS)
    ]
    buttons[0].style = "primary"
    return ReplyKeyboardMarkup(
        keyboard=[buttons[:1], buttons[1:3], buttons[3:]],
        resize_keyboard=True,
        is_persistent=True,
    )


def inline_keyboard(screen, icons, premium=True):
    rows = []
    for i, row in enumerate(screen["rows"]):
        buttons = []
        for j, (label, route, key) in enumerate(row):
            target = (
                {
                    "url": route[1].replace(
                        "ton://transfer/", "https://app.tonkeeper.com/transfer/", 1
                    )
                    if not premium and route[1].startswith("ton://transfer/")
                    else route[1]
                }
                if route[0] == "url"
                else {"callback_data": f"{screen['token']}:{i}:{j}"}
            )
            buttons.append(
                InlineKeyboardButton(
                    **button(label, key, route, icons, premium), **target
                )
            )
        rows.append(buttons)
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


# Reply buttons send their visible text, including fallback emoji.
MENU_LABELS = {label: label for label in MENU}
# Accept the previous fallback keyboard until Telegram receives /start.
MENU_LABELS["🎁 " + next(iter(MENU))] = next(iter(MENU))
for label, glyph in zip(MENU, ("📋", "🏠", "📢", "ℹ️", "❓")):
    MENU_LABELS[f"{glyph} {label}"] = label
for label, key in zip(MENU, MENU_ICONS):
    fallback = button(label, key, [MENU[label]], {}, False)
    MENU_LABELS[fallback["text"]] = label


def resume_keyboard(invoice_id, icons, premium):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    **button(
                        "Вернуться к покупке",
                        "buy",
                        ["xresume", invoice_id],
                        icons,
                        premium,
                    ),
                    callback_data=f"resume:{invoice_id}",
                )
            ]
        ]
    )


def payout_keyboard(pid, icons, premium):
    options = button(
        tr("Открыть заявку"), "withdraw", ["apayment", pid], icons, premium
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(**options, callback_data=f"tonpay:{pid}")]
        ]
    )


def ticket_keyboard(tid, icons, premium):
    options = button(
        tr("Открыть обращение"), "support", ["athread", tid], icons, premium
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(**options, callback_data=f"ticket:{tid}")]
        ]
    )
