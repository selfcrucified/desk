"""Opt-in argument templates for configured EXE commands. No shell substitution."""
from __future__ import annotations

import re
from dataclasses import replace

TOKEN = re.compile(r"\{([\w-]{1,32})\}", re.UNICODE)
MAX_PARAMETERS = 6
MAX_VALUE = 1024


def parameter_names(item):
    """Literal whole-argument placeholders only. Older configurations remain literal."""
    if not item.prompt_args:
        return ()
    if item.kind != "command" or not item.target.lower().endswith(".exe"):
        raise ValueError("Параметры при запуске доступны только для команды EXE.")
    names = tuple(dict.fromkeys(m.group(1) for arg in item.args if (m := TOKEN.fullmatch(arg))))
    if not 1 <= len(names) <= MAX_PARAMETERS:
        raise ValueError(f"Укажи от 1 до {MAX_PARAMETERS} параметров: например, [\"{{файл}}\"].")
    return names


def resolve_parameters(item, values):
    """Return an ephemeral concrete command. Never mutate the saved template."""
    names = parameter_names(item)
    if not isinstance(values, dict) or set(values) != set(names):
        raise ValueError("Не все параметры указаны.")
    for value in values.values():
        if not isinstance(value, str) or not value.strip() or len(value) > MAX_VALUE or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError(f"Параметр должен быть непустой строкой до {MAX_VALUE} символов, без управляющих символов.")
    if not names:
        return item
    args = tuple(values[m.group(1)] if (m := TOKEN.fullmatch(arg)) else arg for arg in item.args)
    return replace(item, args=args, prompt_args=False)
