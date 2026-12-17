from .ui.texts import BLOCKED, CLOSED, DENIED


def restriction(db, u, route, admins):
    if u.blocked:
        return BLOCKED
    if u.id not in admins:
        if db.cfg["maintenance"]:
            return CLOSED
        if route[0].startswith("a"):
            return DENIED
