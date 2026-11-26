"""What a tool call can fail with. The MCP adapter turns both into one-line tool errors (REQ-70, REQ-73)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TypeVar

from researchcore.ports import StoreUnavailable

T = TypeVar("T")


class ToolInputError(ValueError):
    """An argument is invalid; `arg` names it and `reason` says why."""

    def __init__(self, arg: str, reason: str):
        super().__init__(f"{arg}: {reason}")
        self.arg, self.reason = arg, reason


class ServiceUnavailable(RuntimeError):
    """A backing service is down: `neo4j`, `embedder` or `gateway`."""

    def __init__(self, service: str):
        super().__init__(f"{service} is unavailable")
        self.service = service


@contextmanager
def services() -> Iterator[None]:
    """Run port calls so that a port's `StoreUnavailable` surfaces as `ServiceUnavailable`."""
    try:
        yield
    except StoreUnavailable as error:
        raise ServiceUnavailable(error.service) from error


def bounded(name: str, value: int, low: int = 1, high: int = 50) -> int:
    if not low <= value <= high:
        raise ToolInputError(name, f"must be between {low} and {high}")
    return value
