"""Natural-language message IDs. Only local templates go through tr()."""

import json
from pathlib import Path

MESSAGES = json.loads(Path(__file__).with_name("ru.json").read_text(encoding="utf-8"))


def tr(key: str, *args: object) -> str:
    template = MESSAGES.get(key, key)
    return template.format(*args) if args else template
