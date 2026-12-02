"""Environment settings of the agents service (design §7). Pure parsing: no I/O, so it is easy to test."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from researchadapters.e5_embedder import DEFAULT_MODEL as DEFAULT_EMBEDDING_MODEL
from researchadapters.gateway_llm import DEFAULT_RETRY_DELAYS, parse_retry_delays
from researchcore.vault import IndexPolicy

MODES = ("vector", "local", "local+tags", "global")


def _flag(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class AgentSettings:
    vault_path: Path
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
    gateway_retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS  # LLM_GATEWAY_RETRY_DELAYS; () = no retry
    consent: bool = False  # VAULT_CLOUD_CONSENT
    answer_alias: str = "smart"
    judge_alias: str = "judge"
    planner_alias: str = "fast"  # PLANNER_ALIAS: deep-research planner
    extract_alias: str = "extract"  # EXTRACT_ALIAS: deep-research page extraction
    searxng_url: str = "http://localhost:8888"
    local_alias: str | None = "smart_local"
    retrieval: str = "local"
    max_iterations: int = 2
    checkpointer_dsn: str = "postgresql://research:research@localhost:5432/research"

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "AgentSettings":
        if not (vault := env.get("VAULT_PATH", "").strip()):
            raise ValueError("VAULT_PATH is required: the folder with your Obsidian notes")
        retrieval = env.get("ASK_RETRIEVAL", cls.retrieval).strip().lower()
        if retrieval not in MODES:
            raise ValueError(f"ASK_RETRIEVAL must be one of {MODES}, got {retrieval!r}")
        try:
            iterations = int(env.get("ASK_MAX_ITERATIONS", cls.max_iterations))
        except ValueError:
            raise ValueError("ASK_MAX_ITERATIONS must be a whole number") from None
        raw_exclude = env.get("VAULT_EXCLUDE", ".obsidian")
        return cls(
            vault_path=Path(vault),
            output_dir=env.get("RESEARCH_OUTPUT_DIR", "").strip() or cls.output_dir,
            exclude_folders=tuple(part.strip() for part in raw_exclude.split(",") if part.strip()),
            private_tag=env.get("PRIVATE_TAG", "private").strip() or "private",
            index_research_output=_flag(env.get("INDEX_RESEARCH_OUTPUT")),
            embedding_model=env.get("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL).strip(),
            neo4j_uri=env.get("NEO4J_URI", cls.neo4j_uri),
            neo4j_user=env.get("NEO4J_USER", cls.neo4j_user),
            neo4j_password=env.get("NEO4J_PASSWORD", cls.neo4j_password),
            gateway_url=env.get("LLM_GATEWAY_URL", cls.gateway_url),
            gateway_key=env.get("LLM_GATEWAY_KEY", "").strip(),
            gateway_retry_delays=parse_retry_delays(env.get("LLM_GATEWAY_RETRY_DELAYS")),
            consent=_flag(env.get("VAULT_CLOUD_CONSENT")),
            answer_alias=env.get("ANSWER_ALIAS", cls.answer_alias),
            judge_alias=env.get("JUDGE_ALIAS", cls.judge_alias),
            planner_alias=env.get("PLANNER_ALIAS", cls.planner_alias),
            extract_alias=env.get("EXTRACT_ALIAS", cls.extract_alias),
            searxng_url=env.get("SEARXNG_URL", cls.searxng_url),
            local_alias=env.get("LOCAL_ALIAS", "smart_local").strip() or None,
            retrieval=retrieval,
            max_iterations=max(0, iterations),
            checkpointer_dsn=env.get("CHECKPOINTER_DSN", cls.checkpointer_dsn),
        )

    def policy(self) -> IndexPolicy:
        return IndexPolicy(
            exclude_folders=self.exclude_folders,
            private_tag=self.private_tag,
            output_dir=self.output_dir,
            index_output=self.index_research_output,
        )
