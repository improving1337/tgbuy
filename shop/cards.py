"""Card numbers are encrypted before building any persisted screen."""

import os
import re

from cryptography.fernet import Fernet, InvalidToken

from .config import ROOT, settings


def cipher(create=False):
    if settings.payout_card_key:
        return Fernet(settings.payout_card_key.get_secret_value())
    path = ROOT / ".payout.key"
    if create and not path.exists():
        try:
            with os.fdopen(
                os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
            ) as file:
                file.write(Fernet.generate_key())
        except FileExistsError:
            pass
    return Fernet(path.read_bytes().strip())


def seal(text, uid, n):
    pan = text.replace(" ", "").replace("-", "")
    if not re.fullmatch("[0-9]{16,19}", pan) or len(set(pan)) == 1:
        raise ValueError
    digits = [int(d) for d in reversed(pan)]
    if (
        sum(digits[::2]) + sum(2 * d - (9 if d >= 5 else 0) for d in digits[1::2])
    ) % 10:
        raise ValueError
    return cipher(True).encrypt(f"{uid}:{n}:{pan}".encode()).decode(), pan[-4:]


def unseal(token, uid, n, last):
    try:
        prefix, pan = cipher().decrypt(token.encode()).decode().rsplit(":", 1)
        if prefix != f"{uid}:{n}" or pan[-4:] != last:
            raise ValueError
        return pan
    except (InvalidToken, OSError, AttributeError) as exc:
        raise ValueError from exc
