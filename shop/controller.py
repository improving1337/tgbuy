from dataclasses import asdict
from secrets import token_hex

from .access import restriction
from .models import Audit, Order, Payment, Ticket, User, now
from .ui.base import View, home, rub
from .ui.management import manage
from .ui.start_links import greeting, manage_links
from .ui.texts import INVALID, MENU, STALE, TEXT_ONLY
from .user import route


def target(screen, message, callback):
    if callback:
        # Notification buttons survive later navigation. Admin access is
        # checked below before resolving the requested record.
        if callback.startswith("resume:") and callback[7:].isdecimal():
            return ["xresume", int(callback[7:])], None
        if callback.startswith("tonpay:") and callback[7:].isdecimal():
            return ["apayment", int(callback[7:])], None
        if callback.startswith("ticket:"):
            value = callback[7:]
            if not value.isdecimal():
                raise ValueError
            return ["athread", int(value)], None
        token, i, j = callback.split(":")
        if token != screen.get("token") or not i.isdecimal() or not j.isdecimal():
            raise ValueError
        path = screen["rows"][int(i)][int(j)][1]
        if path[0] == "url":
            raise ValueError
        return path, None
    if message in MENU:
        return [MENU[message]], None
    command = message.partition(" ")[0].split("@")[0]
    if command in ("/start", "/admin", "/menu"):
        return [command[1:]], None
    if screen.get("input"):
        return screen["input"], message
    return ["home"], None


def interact(
    db,
    uid,
    name,
    message,
    callback,
    admins,
    bot,
    update=0,
    files=None,
    display_name=None,
):
    new = uid not in db[User]
    if new:
        parent = None
        if message.startswith("/start ref_") and message[11:].isdecimal():
            candidate = int(message[11:][:20])
            if candidate != uid and candidate in db[User]:
                parent = candidate
        u = db.add(User, id=uid, name=name, parent=parent)
    else:
        u = db[User][uid]
    if update and u.update == update:
        return None, STALE
    u.name = name
    u.display_name = display_name or name
    u.seen = now()
    day = u.seen.date().isoformat()
    if day not in u.visits:
        u.visits = [*u.visits[-29:], day]
    u.update = update
    try:
        path, text = target(u.screen, message, callback)
    except (ValueError, KeyError, IndexError):
        return None, STALE
    denied = restriction(db, u, path, admins)
    if denied:
        return None, denied
    if files:
        if path[0] != "aunits" or uid not in admins:
            return None, STALE
        text = files
    elif not callback and not message:
        return None, TEXT_ONLY
    key, *args = path
    if key == "apayment" and args[0] not in db[Payment]:
        return None, STALE
    if key == "athread" and args[0] not in db[Ticket]:
        return None, STALE
    if key in ("reviews", "write", "rate", "review", "areviews", "areview") or (
        key in ("areason", "aapply") and args[0][0] == "review"
    ):
        return None, STALE
    # Do not apply an old admin preview after another administrator changed data.
    if key in ("aapply", "asystoggle", "asysfee", "asysmove") and u.screen.get(
        "revision"
    ) != max(db[Audit], default=0):
        return None, STALE
    try:
        if key == "menu":
            v = View(
                text=f"👛 Ваш баланс: <b>{rub(u.total)}</b>\nВыберите раздел в меню ниже.",
                reply=True,
            )
        elif key in ("start", "home"):
            special = greeting(db, message) if key == "start" else None
            v = special or home(db, u, display_name or name)
        elif key.startswith("alink"):
            v = manage_links(db, key, args, text, bot)
        elif key.startswith("a"):
            v = manage(db, u, key, args, text)
        else:
            v = route(db, u, key, args, text, bot)
    except (ValueError, OverflowError):
        return None, INVALID
    # Leaving checkout invalidates its quote even through a reply-menu shortcut.
    if key not in ("confirm", "change", "cancelorder"):
        for row in u.screen.get("rows", []):
            for _, r, _ in row:
                if r[0] == "confirm" and db[Order][r[1]].status == "pending":
                    db[Order][r[1]].status = "cancel"
    u.screen = {**asdict(v), "token": token_hex(8)}
    if key.startswith("a"):
        u.screen["revision"] = max(db[Audit], default=0)
    return u.screen, None
