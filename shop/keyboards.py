from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from .icons import MENU_ICONS, button
from .ui.texts import MENU


def reply_keyboard(icons, premium=True):
    buttons = [
        KeyboardButton(**button(label, key, [MENU[label]], icons, premium))
        for label, key in zip(MENU, MENU_ICONS)
    ]
    return ReplyKeyboardMarkup(
        keyboard=[buttons[i : i + 2] for i in range(0, 6, 2)],
        resize_keyboard=True,
        is_persistent=True,
    )


def inline_keyboard(screen, icons, premium=True):
    rows = []
    for i, row in enumerate(screen["rows"]):
        buttons = []
        for j, (label, route, key) in enumerate(row):
            target = (
                {"url": route[1]}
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
for label, key in zip(MENU, MENU_ICONS):
    fallback = button(label, key, [MENU[label]], {}, False)
    MENU_LABELS[fallback["text"]] = label
