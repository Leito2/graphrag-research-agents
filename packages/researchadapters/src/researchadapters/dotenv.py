"""Read the repo's `.env` file (KEY=value lines) under the real environment, which always wins.

Values are never printed or logged: the file holds the gateway key.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path


def environment(path: Path, base: Mapping[str, str]) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[key.strip()] = value
    return {**values, **base}
