"""Embedder decorator with an on-disk cache (ADR-020): a chunk text is embedded once per model, ever.

Indexing a snapshot re-reads text the live index already embedded; on this CPU that saves about 50 minutes.
The key is the SHA-256 of the text, so the cache file holds no note text.
"""

import hashlib
import re
import sqlite3
from array import array
from pathlib import Path

from researchcore.ports import Embedder


class CachingEmbedder:
    def __init__(self, inner: Embedder, cache_dir: Path, model: str):
        self._inner = inner
        self.dim = inner.dim
        cache_dir.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(cache_dir / f"{re.sub(r'[^A-Za-z0-9._-]', '_', model)}.sqlite")
        self._db.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, vector BLOB NOT NULL)")
        self.hits = self.misses = 0

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        keys = [self._key(t) for t in texts]
        found: dict[str, list[float]] = {}
        for i in range(0, len(keys), 500):  # SQLite caps the number of query parameters
            batch = keys[i : i + 500]
            rows = self._db.execute(
                f"SELECT key, vector FROM vectors WHERE key IN ({','.join('?' * len(batch))})", batch
            )
            found.update({key: array("f", blob).tolist() for key, blob in rows})
        missing = [i for i, key in enumerate(keys) if key not in found]
        if missing:
            fresh = self._inner.embed_passages([texts[i] for i in missing])
            self._db.executemany(
                "INSERT OR REPLACE INTO vectors VALUES (?, ?)",
                [(keys[i], array("f", v).tobytes()) for i, v in zip(missing, fresh, strict=True)],
            )
            self._db.commit()
            found.update({keys[i]: array("f", v).tolist() for i, v in zip(missing, fresh, strict=True)})
        self.hits += len(texts) - len(missing)
        self.misses += len(missing)
        return [found[key] for key in keys]

    def embed_query(self, text: str) -> list[float]:
        return self._inner.embed_query(text)
