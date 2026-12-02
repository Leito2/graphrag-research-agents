"""Environment settings of the evaluation service (GRA-002 design §11). Vault settings come from `ingest`."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ingest.settings import Settings as VaultSettings
from researchadapters.gateway_llm import DEFAULT_RETRY_DELAYS, parse_retry_delays


def _flag(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class EvalSettings:
    vault: VaultSettings
    eval_home: Path
    repo_root: Path
    consent: bool
    gateway_url: str = "http://localhost:8080/v1"
    gateway_key: str = field(default="", repr=False)  # a secret: never printed or written
    gateway_retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS  # LLM_GATEWAY_RETRY_DELAYS; () = no retry
    eval_neo4j_uri: str = "bolt://localhost:7689"
    answer_alias: str = "smart"
    judge_alias: str = "judge"
    generator_alias: str = "fast"
    local_alias: str | None = "smart_local"
    summary_alias: str = "extract"  # community summaries (GRA-003 spec gate decision 2)
    answer_family: str = "gemma"  # family of the answering alias's first link (REQ-29)
    # an "absent" topic must score below this in the eval index. e5 scores sit high: off-topic questions
    # measured 0.900-0.924 and vault topics 0.923-0.942 (2026-12-01, snapshot 20261201-dcfc5d1c)
    unanswerable_max_score: float = 0.92

    @classmethod
    def from_env(cls, env: Mapping[str, str], repo_root: Path) -> "EvalSettings":
        return cls(
            vault=VaultSettings.from_env(env),
            eval_home=Path(env.get("EVAL_HOME") or Path.home() / "graphrag-eval"),
            repo_root=repo_root,
            consent=_flag(env.get("VAULT_CLOUD_CONSENT")),
            gateway_url=env.get("LLM_GATEWAY_URL", cls.gateway_url),
            gateway_key=env.get("LLM_GATEWAY_KEY", ""),
            gateway_retry_delays=parse_retry_delays(env.get("LLM_GATEWAY_RETRY_DELAYS")),
            eval_neo4j_uri=env.get("EVAL_NEO4J_URI", cls.eval_neo4j_uri),
            answer_alias=env.get("ANSWER_ALIAS", cls.answer_alias),
            judge_alias=env.get("JUDGE_ALIAS", cls.judge_alias),
            generator_alias=env.get("GENERATOR_ALIAS", cls.generator_alias),
            local_alias=env.get("LOCAL_ALIAS", "smart_local") or None,
            summary_alias=env.get("SUMMARY_ALIAS", cls.summary_alias),
            answer_family=env.get("ANSWER_FAMILY", cls.answer_family),
            unanswerable_max_score=float(env.get("UNANSWERABLE_MAX_SCORE", cls.unanswerable_max_score)),
        )
