"""Shared by the Neo4j adapters: the driver, and an outage turned into `StoreUnavailable` (REQ-73)."""

import functools
import inspect

from neo4j import GraphDatabase
from neo4j.exceptions import ServiceUnavailable, SessionExpired

from researchcore.ports import StoreUnavailable


def connect(uri: str, user: str, password: str, max_retry_seconds: float | None = None, **config):
    """`max_retry_seconds` bounds how long a query retries a dead connection (driver default: 30 s)."""
    if max_retry_seconds is not None:
        config["max_transaction_retry_time"] = max_retry_seconds
    return GraphDatabase.driver(uri, auth=(user, password), **config)


def raises_store_unavailable(cls):
    """Wrap the public methods: a driver that cannot reach Neo4j raises `StoreUnavailable("neo4j")`."""

    def guard(method):
        @functools.wraps(method)
        def guarded(*args, **kwargs):
            try:
                return method(*args, **kwargs)
            except (ServiceUnavailable, SessionExpired) as error:
                raise StoreUnavailable("neo4j") from error

        return guarded

    for name, member in list(vars(cls).items()):
        if inspect.isfunction(member) and not name.startswith("_") and name != "close":
            setattr(cls, name, guard(member))
    return cls
