from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from .icons import MENU_ICONS
from .ui.texts import MENU


def reply_keyboard(icons):
    buttons = [
        KeyboardButton(text=label, icon_custom_emoji_id=icons.get(key))
        for label, key in zip(MENU, MENU_ICONS)
    ]
    return ReplyKeyboardMarkup(
        keyboard=[buttons[i : i + 2] for i in range(0, 6, 2)],
        resize_keyboard=True,
        is_persistent=True,
    )


def inline_keyboard(screen, icons):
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
                    text=label, icon_custom_emoji_id=icons.get(key), **target
                )
            )
        rows.append(buttons)
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
