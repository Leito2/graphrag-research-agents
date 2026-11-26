"""Local multilingual embeddings (ADR-015): multilingual-e5-small through fastembed, no network at query time.

e5 needs a prefix: "passage: " for indexed text and "query: " for questions. Embedding is local and is not an
LLM call, so no vault text leaves the machine for indexing (REQ-13, REQ-21).
"""
import os
from pathlib import Path

from researchcore.ports import StoreUnavailable

DEFAULT_MODEL = "intfloat/multilingual-e5-small"
_DIM = 384
_REGISTERED: set[str] = set()          # fastembed refuses to register the same custom model twice


def _default_cache() -> str:
    return os.environ.get("FASTEMBED_CACHE_PATH") or str(Path.home() / ".cache" / "fastembed")


class E5Embedder:
    dim = _DIM

    def __init__(self, model_name: str = DEFAULT_MODEL, cache_dir: str | None = None, model=None,
                 batch_size: int = 32):
        self._name, self._cache_dir, self._batch_size = model_name, cache_dir or _default_cache(), batch_size
        self._model = model                           # injected in tests; otherwise loaded on first use

    def _load(self):
        if self._model is None:
            try:
                self._model = self._download_or_open()
            except Exception as error:  # noqa: BLE001 - missing model, no network, corrupt cache: all "unavailable"
                raise StoreUnavailable("embedder", f"cannot load {self._name}: {error}") from error
        return self._model

    def _download_or_open(self):
        from fastembed import TextEmbedding
        from fastembed.common.model_description import ModelSource, PoolingType

        # fastembed ships only the large e5 variant (2.24 GB), so the small one is registered by hand
        # from its official ONNX export, with mean pooling and normalization like the original model.
        if self._name not in _REGISTERED:
            TextEmbedding.add_custom_model(
                model=self._name, pooling=PoolingType.MEAN, normalization=True,
                sources=ModelSource(hf=self._name), dim=_DIM, model_file="onnx/model.onnx")
            _REGISTERED.add(self._name)
        return TextEmbedding(model_name=self._name, cache_dir=self._cache_dir)

    def _embed(self, prefix: str, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._load().embed([prefix + t for t in texts], batch_size=self._batch_size)
        return [v.tolist() for v in vectors]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._embed("passage: ", texts)

    def embed_query(self, text: str) -> list[float]:
        return self._embed("query: ", [text])[0]
