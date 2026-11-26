"""Environment settings of the MCP servers. Pure parsing: no I/O. The vault itself is never read."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from researchadapters.e5_embedder import DEFAULT_MODEL as DEFAULT_EMBEDDING_MODEL
from researchcore.vault import IndexPolicy


def _flag(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class McpSettings:
    output_dir: str = "99 - Research Agent"
    exclude_folders: tuple[str, ...] = (".obsidian",)
    private_tag: str = "private"
    index_research_output: bool = False
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "research-dev-only"
    gateway_url: str = "http://localhost:8080/v1"
    gateway_key: str = field(default="", repr=False)  # a secret: never printed or written
    consent: bool = False  # VAULT_CLOUD_CONSENT
    answer_alias: str = "smart"
    local_alias: str | None = "smart_local"

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "McpSettings":
        exclude = env.get("VAULT_EXCLUDE", ".obsidian")
        return cls(
            output_dir=env.get("RESEARCH_OUTPUT_DIR", "").strip() or cls.output_dir,
            exclude_folders=tuple(part.strip() for part in exclude.split(",") if part.strip()),
            private_tag=env.get("PRIVATE_TAG", "private").strip() or "private",
            index_research_output=_flag(env.get("INDEX_RESEARCH_OUTPUT")),
            embedding_model=env.get("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL).strip(),
            neo4j_uri=env.get("NEO4J_URI", cls.neo4j_uri),
            neo4j_user=env.get("NEO4J_USER", cls.neo4j_user),
            neo4j_password=env.get("NEO4J_PASSWORD", cls.neo4j_password),
            gateway_url=env.get("LLM_GATEWAY_URL", cls.gateway_url),
            gateway_key=env.get("LLM_GATEWAY_KEY", "").strip(),
            consent=_flag(env.get("VAULT_CLOUD_CONSENT")),
            answer_alias=env.get("ANSWER_ALIAS", cls.answer_alias),
            local_alias=env.get("LOCAL_ALIAS", "smart_local").strip() or None,
        )

    def policy(self) -> IndexPolicy:
        return IndexPolicy(
            exclude_folders=self.exclude_folders,
            private_tag=self.private_tag,
            output_dir=self.output_dir,
            index_output=self.index_research_output,
        )
