"""Environment settings of the ingest service (design §11). Pure parsing: no I/O, so it is easy to test."""
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from researchadapters.e5_embedder import DEFAULT_MODEL as DEFAULT_EMBEDDING_MODEL
from researchcore.vault import IndexPolicy

OBSERVERS = ("native", "polling")


def _flag(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    vault_path: Path
    exclude_folders: tuple[str, ...] = (".obsidian",)
    private_tag: str = "private"
    output_dir: str | None = None
    index_research_output: bool = False
    observer: str = "native"
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "research-dev-only"
    metrics_path: Path = Path("mlruns/metrics.jsonl")
    gateway_url: str = "http://localhost:8080/v1"  # needed only by `communities` (REQ-56)
    gateway_key: str = field(default="", repr=False)  # a secret: never printed or written
    summary_alias: str = "extract"
    local_alias: str | None = "smart_local"
    consent: bool = False  # VAULT_CLOUD_CONSENT

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        if not (vault := env.get("VAULT_PATH", "").strip()):
            raise ValueError("VAULT_PATH is required: the folder with your Obsidian notes")
        observer = env.get("INGEST_OBSERVER", "native").strip().lower()
        if observer not in OBSERVERS:
            raise ValueError(f"INGEST_OBSERVER must be one of {OBSERVERS}, got {observer!r}")
        raw_exclude = env.get("VAULT_EXCLUDE", ".obsidian")
        exclude = tuple(part.strip() for part in raw_exclude.split(",") if part.strip())
        return cls(
            vault_path=Path(vault),
            exclude_folders=exclude,
            private_tag=env.get("PRIVATE_TAG", "private").strip() or "private",
            output_dir=env.get("RESEARCH_OUTPUT_DIR", "").strip() or None,
            index_research_output=_flag(env.get("INDEX_RESEARCH_OUTPUT")),
            observer=observer,
            embedding_model=env.get("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL).strip(),
            neo4j_uri=env.get("NEO4J_URI", cls.neo4j_uri),
            neo4j_user=env.get("NEO4J_USER", cls.neo4j_user),
            neo4j_password=env.get("NEO4J_PASSWORD", cls.neo4j_password),
            metrics_path=Path(env.get("METRICS_PATH", str(cls.metrics_path))),
            gateway_url=env.get("LLM_GATEWAY_URL", cls.gateway_url),
            gateway_key=env.get("LLM_GATEWAY_KEY", "").strip(),
            summary_alias=env.get("SUMMARY_ALIAS", cls.summary_alias),
            local_alias=env.get("LOCAL_ALIAS", "smart_local").strip() or None,
            consent=_flag(env.get("VAULT_CLOUD_CONSENT")),
        )

    def policy(self) -> IndexPolicy:
        return IndexPolicy(exclude_folders=self.exclude_folders, private_tag=self.private_tag,
                           output_dir=self.output_dir, index_output=self.index_research_output)
