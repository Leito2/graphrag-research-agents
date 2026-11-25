import numpy as np
import pytest

from researchadapters.e5_embedder import DEFAULT_MODEL, E5Embedder


class StubModel:
    """Stands in for fastembed's TextEmbedding: records what it was asked to embed."""

    def __init__(self):
        self.seen: list[str] = []

    def embed(self, texts, batch_size=32):
        for text in texts:
            self.seen.append(text)
            yield np.array([float(len(text)), 1.0, 0.0])


def test_passages_and_queries_get_the_prefixes_e5_requires():
    stub = StubModel()
    embedder = E5Embedder(model=stub)
    passages = embedder.embed_passages(["first chunk", "second chunk"])
    query = embedder.embed_query("what is a chunk?")
    assert stub.seen == ["passage: first chunk", "passage: second chunk", "query: what is a chunk?"]
    assert passages[0] == [float(len("passage: first chunk")), 1.0, 0.0] and isinstance(passages[0], list)
    assert query[0] == float(len("query: what is a chunk?"))


def test_no_texts_means_no_model_call_and_the_model_loads_lazily():
    embedder = E5Embedder(model_name="never-downloaded-because-never-used")
    assert embedder.embed_passages([]) == []
    assert embedder.dim == 384


@pytest.mark.integration
def test_real_model_embeds_multilingual_text_within_the_memory_budget(capsys):
    import psutil

    embedder = E5Embedder(model_name=DEFAULT_MODEL)
    english = embedder.embed_passages(["The KV cache stores attention keys and values to speed decoding."])[0]
    unrelated = embedder.embed_passages(["Receta de paella valenciana con arroz bomba y azafrán."])[0]
    query = embedder.embed_query("¿Cómo acelera la inferencia el caché KV de un LLM?")
    spanish_paraphrase = embedder.embed_passages(["El caché KV guarda claves y valores de atención."])[0]

    def cosine(a, b):
        a, b = np.array(a), np.array(b)
        return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))

    assert len(english) == 384
    assert cosine(query, english) > cosine(query, unrelated)                  # across languages
    assert cosine(query, spanish_paraphrase) > cosine(query, unrelated)
    rss = psutil.Process().memory_info().rss / 2**20
    with capsys.disabled():
        print(f"\ne5-small fp32 process RSS after embedding: {rss:.0f} MiB")
    assert rss < 2500


def test_two_embedders_in_one_process_register_the_custom_model_only_once(monkeypatch):
    import fastembed

    registered: list[str] = []

    class FakeTextEmbedding:
        @classmethod
        def add_custom_model(cls, model, **kwargs):
            if model in registered:                    # what the real fastembed does
                raise ValueError(f"Model {model} is already registered in TextEmbedding")
            registered.append(model)

        def __init__(self, model_name, cache_dir=None):
            self.model_name = model_name

        def embed(self, texts, batch_size=32):
            return iter(np.zeros((len(texts), 3)))

    monkeypatch.setattr(fastembed, "TextEmbedding", FakeTextEmbedding)
    monkeypatch.setattr("researchadapters.e5_embedder._REGISTERED", set())
    E5Embedder(model_name="unit-test-model").embed_query("one")
    E5Embedder(model_name="unit-test-model").embed_query("two")
    assert registered == ["unit-test-model"]
