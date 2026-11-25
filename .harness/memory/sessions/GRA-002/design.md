# Design — GRA-002 (M2): evaluation harness and baseline B0

**Inputs:** `proposal.md` (with the spec-gate decisions), `requirements.md` (REQ-22 – REQ-38, spec gate approved
2026-11-25), the GRA-001 code and review. **Architecture:** hexagonal (ADR-012). New decisions: ADR-017 – ADR-021.

## 1. Scope
In scope:
- an LLM port and its P0 adapter, with the cloud policy and the redactor;
- the evaluation snapshot, the hidden-link copy and a dedicated evaluation index;
- question sets v0 and their hand review;
- the `vector` retrieval mode and the answerer shared by every mode;
- the evaluation run with its metrics;
- an `evaluation` CLI service, and a CI job on the gateway mock.

Out of scope: graph retrieval modes (GRA-003), agents and the Writer (GRA-004), Langfuse, Presidio.

## 2. Shape

```
 driving side                     core (researchcore)                                driven side
 services/evaluation (CLI) ──► eval.snapshot / hidden_links / questions / metrics ──► Snapshotter ◄─ fs_snapshot
   snapshot | hidden-links       retrieval.VectorRetriever ─► ports: VectorStore, Embedder     (GRA-001 adapters)
   generate | review | run       answering.Answerer        ─► LLM ◄─ researchadapters.gateway_llm (httpx → P0)
                                 llm.policy (consent, alias)   ResultSink ◄─ results_fs (+ MLflow if configured)
                                 llm.redact (pure)
```

The core decides *what* to ask, retrieve and score. Adapters do the HTTP calls, the file copies and the result
writes. All scoring is unit-tested with a scripted fake LLM.

## 3. Modules

| Where | Module | Role |
|---|---|---|
| `researchcore/ports.py` | | Adds `LLM` and `Snapshotter` (§4). |
| `researchcore/llm/` | `policy.py` | `CloudPolicy(consent, local_alias)`: picks the alias for a call that carries vault text (REQ-23). |
| | `redact.py` | Pure redactor: emails, phone numbers, URLs with token-like query parameters, API-key-like strings (REQ-21). Returns the text and counts per kind. |
| | `client.py` | `VaultAwareLLM`: wraps the port. Every call says whether it carries vault text; if so it is redacted and routed by the policy. It records a `CallRecord` without text (REQ-22). |
| `researchcore/retrieval/` | `vector.py` | `VectorRetriever(vectors, embedder, k)`: top-k chunks as `Evidence` (REQ-33). Later modes implement the same `retrieve(question) -> list[Evidence]`. |
| `researchcore/answering/` | `answerer.py`, `prompt.py` | One fixed prompt and JSON schema for every mode (REQ-34). Returns claims with chunk citations, or "insufficient evidence" (REQ-05, REQ-08). |
| `researchcore/eval/` | `snapshot.py` | Manifest model and verification: missing, extra and changed notes (REQ-25, REQ-26). |
| | `hidden_links.py` | Seeded choice of 10% of the resolved note-to-note links, their removal from the note text, and the query for each removed link (§7). |
| | `questions.py` | Question model, generation prompts per type, mix check (REQ-28), stratified review sample (REQ-30), applying reviews (REQ-31). |
| | `metrics.py` | Correctness, citation precision, abstention F1, Recall@10, judge agreement; per type and mode (REQ-35, REQ-37). |
| | `run.py` | `EvalRun`: verifies the snapshot, answers, judges, aggregates, marks the run invalid on any degraded judgment (REQ-36). |
| `researchadapters/` | `gateway_llm.py` | `GatewayLLM`: OpenAI-compatible `POST /v1/chat/completions` with httpx; reads `X-Gateway-Provider` and `X-Gateway-Degraded`; maps "no provider" to `GatewayUnavailable` (REQ-07). |
| | `fs_snapshot.py` | Copies eligible notes into `EVAL_HOME/snapshots/<id>/`, writes the manifest, writes the hidden-link copy. |
| | `caching_embedder.py` | Embedder decorator with an on-disk cache keyed by the SHA-256 of the text (ADR-020). |
| | `results_fs.py` | Writes aggregate results to `eval/results/<run>.json` (repository) and logs them to MLflow when `MLFLOW_TRACKING_URI` is set, after dropping `content_`/`text_`/`doc_` keys (ADR-INH-009). |
| `services/evaluation/` (new) | `__main__.py`, `settings.py`, `wiring.py` | CLI `python -m evaluation snapshot|hidden-links|index|generate|review|run`. `make eval` runs the whole chain. |
| `llm-gateway` (P0 repo) | `config/routes.yaml`, `api/chat.py`, `clients.example.yaml` | Alias `smart_local` (Ollama → mock); header `X-Gateway-Degraded`; `agents-p4` allowed `smart_local` (ADR-018). |

## 4. Ports

```python
@dataclass(frozen=True)
class Completion:
    text: str
    provider: str            # "google", "groq", "ollama", "mock"…
    model: str
    degraded: bool           # the gateway marked the answering link degraded, or it is the mock
    prompt_tokens: int
    completion_tokens: int

class LLM(Protocol):
    def complete(self, alias: str, messages: list[dict], *, json_schema: dict | None = None,
                 max_tokens: int | None = None) -> Completion

class Snapshotter(Protocol):
    def create(self, snapshot_id: str, notes: dict[str, str]) -> Manifest     # path -> text
    def load_manifest(self, snapshot_id: str) -> Manifest
    def current(self, snapshot_id: str) -> dict[str, str]                      # path -> hash, read now
```

`Evidence` (from `research/contracts.py`) is reused: a chunk becomes `Evidence(locator="<note>#<heading>",
content_hash=<chunk hash>, untrusted=False)`.

## 5. LLM calls and privacy (REQ-21 – REQ-24)

Every call goes through `VaultAwareLLM.complete(alias, messages, carries_vault_text=...)`:

1. **Exclusion (REQ-24).** Evidence only comes from the index, and excluded or private notes are never indexed
   (GRA-001, REQ-16). As a second line, the client refuses a message that contains a chunk id whose note path is
   in the policy's excluded set.
2. **Redaction (REQ-21).** Every message part that carries vault text is redacted. The redaction counts go into the
   call record; the redacted spans do not.
3. **Routing (REQ-23).**
   - With consent on, the requested alias is used.
   - With consent off, every call that carries vault text goes to `smart_local`, whatever alias was requested.
     Without that alias configured, the client raises `ConsentRequired` and no request is sent.
   - Calls that do not carry vault text are not rerouted. Question generation from notes *does* carry vault text.
4. **Record (REQ-22).** `CallRecord(alias, provider, model, degraded, prompt_tokens, completion_tokens, redactions)`.
   It contains no text.

Question generation needs JSON. P0's structured-output support validates `response_format: json_schema` and
repairs it once. P4 parses and validates again, and retries once on invalid JSON.

## 6. Snapshot, evaluation index and data locations (REQ-25 – REQ-27, ADR-019)

- **`EVAL_HOME`** (default `~/graphrag-eval`, refused if it is inside the repository or the vault) holds:
  - `snapshots/<id>/notes/…` and `snapshots/<id>/hidden/…`;
  - `sets/<version>/questions.jsonl` and `sets/<version>/reviews.jsonl`;
  - `runs/<run>/answers.jsonl`.
- **In the repository** live `eval/snapshot/<id>.manifest.json` (path → SHA-256), `eval/sets/<version>.meta.json`
  (counts per type, generator alias, seed, rejection rates) and `eval/results/<run>.json` (aggregates only).
  Note text never enters the repository (REQ-27).
- **Snapshot id:** `YYYYMMDD-<first 8 hex of the manifest hash>`.
- **One evaluation index, on the hidden-link copy (ADR-019).** Neo4j Community has one user database, and the live
  index must not be touched (R9). So a third container, `neo4j-eval` (compose profile `eval`, port 7689), indexes
  `snapshots/<id>/hidden/` with the GRA-001 `Indexer`. Questions and link prediction both run on it.
  - Questions are generated only from links that were **not** hidden, so no ground truth relies on a removed link.
  - This setup is slightly unfavorable to graph modes, which have 10% fewer links. That bias is conservative for
    the project's claim.
- **Verification (REQ-26):** before a run, `Snapshotter.current()` re-hashes the snapshot folder and compares it
  with the manifest; any missing, extra or changed note stops the run with the list.

## 7. Hidden links and link prediction (REQ-32, ADR-021)

1. Candidate links are resolved note-to-note wikilinks between two distinct indexable notes, without embeds.
2. A seeded RNG (seed stored in the set metadata) picks 10%, at most one per (source, target) pair.
3. In the hidden copy, each chosen `[[target|alias]]` is replaced by its alias, or by the bare target name for a
   link without an alias. The words stay; only the link goes. The structural graph loses the edge, and the text
   keeps its meaning.
4. **The query for a hidden link** is the paragraph that contained it, as it reads in the hidden copy.
   - **Recall@10:** the target note is among the first 10 distinct notes retrieved for that query, after excluding
     the source note.
   - This query is the same for every mode: B0 embeds it, and GRA-003's local search will also seed from the
     source note.

## 8. Question sets (REQ-28 – REQ-31)

**Generation**, with the `fast` alias (spec gate decision 3):

| Type | Input to the generator | Expected answer |
|---|---|---|
| one-hop (30%) | one note | short answer + source note |
| multi-hop (30%) | a chain of 2–3 notes along not-hidden links | answer that needs every note |
| comparison (15%) | two linked or same-folder notes | contrast + both notes |
| global (10%) | the titles and tags of one top-level folder | reference summary written by the generator |
| unanswerable (15%) | a topic absent from the vault: generated, then checked against the index (top-1 similarity under a threshold) | "insufficient evidence" |

- Each question is stored with `id`, `type`, `question`, `expected`, `sources`, `generator` (alias + model) and
  `seed`.
- The mix is checked against the 30 / 30 / 15 / 10 / 15 target ± 5 points (REQ-28).
- **Review (REQ-30, REQ-31):**
  - `python -m evaluation review` draws the stratified 10% sample with the set's seed (≥ 1 per type) and writes a
    review file in `EVAL_HOME`. The user marks each question `ok | ambiguous | wrong | leaks-answer`, with an
    optional note.
  - `run` refuses a set whose sample is not fully reviewed.
  - Rejected questions are excluded from every metric, and the rejection rates per type go into the set metadata.

## 9. Answering (REQ-05, REQ-08, REQ-33, REQ-34)

- **Prompt and output.** `Answerer` sends one prompt (system rules + numbered evidence blocks + question). The
  output schema is `{"insufficient_evidence": bool, "claims": [{"text": str, "citations": [int]}]}`, where each
  citation is an evidence number.
  - Claims with no valid citation are dropped.
  - If no claim survives, the answer is "insufficient evidence".
- **Same conditions for every mode.** The prompt, `k = 8` and the alias (`smart`) are shared by every mode
  (REQ-34). The mode only supplies the `Evidence` list.
- **Untrusted evidence.** Evidence blocks are delimited and declared as data (ADR-005). Web evidence does not exist
  yet, but the prompt is already shaped for it.

## 10. Metrics and the run (REQ-35 – REQ-38)

**Metrics**

| Metric | Definition |
|---|---|
| Answer correctness | `judge` alias returns `{"correct": bool}` comparing answer vs expected answer; share of correct, per type. Unanswerable questions are scored by abstention instead. |
| Citation precision | share of cited chunks whose note is in the question's `sources` (deterministic, no LLM). |
| Abstention F1 | positives = questions answered "insufficient evidence"; ground truth = type `unanswerable`. |
| Recall@10 | §7, per mode. |
| Judge agreement (REQ-37) | on the reviewed sample, the judge's verdict on the expected answer vs the human `ok`; Cohen's kappa and raw agreement. |

**The run**

- Each run records: snapshot id, set version, mode, aliases, the models that actually answered, the token totals,
  and the judgments produced by degraded links.
- Any degraded judgment marks the run `invalid` (REQ-36). The results file says so, and the CLI exits non-zero.
- **CI (REQ-38):**
  - A synthetic fixture vault (about 15 notes, committed, public) and a committed fixture question set run the
    pipeline end to end against P0 started with `GW_ENV=test`, where only the mock answers.
  - The run must finish and must come out `invalid`, which proves the degraded guard works.
  - Generation is unit-tested with the scripted fake LLM; the mock cannot produce JSON.

## 11. Configuration
- **New in `.env.example`:**
  - `LLM_GATEWAY_URL` and `LLM_GATEWAY_KEY` (already listed);
  - `EVAL_HOME`, `EVAL_NEO4J_URI=bolt://localhost:7689`;
  - `ANSWER_ALIAS=smart`, `JUDGE_ALIAS=judge`, `GENERATOR_ALIAS=fast`, `LOCAL_ALIAS=smart_local`.
- **Compose:** `neo4j-eval` with profile `eval`, port 7689.
- The gateway key is a secret: it is read from the environment and never logged or written to results.

## 12. Alternatives considered

| Decision | Chosen | Rejected and why |
|---|---|---|
| LLM client (ADR-017) | Own small httpx adapter behind an `LLM` port | **OpenAI SDK:** a heavy dependency for one endpoint, and it hides the `X-Gateway-*` headers. **LangChain chat model:** framework in the call path; LangGraph arrives in GRA-004 and does not need it. |
| Degraded detection (ADR-018) | P0 adds `X-Gateway-Degraded`; P4 also treats `mock` as degraded | **A list of degraded models in P4:** duplicates `routes.yaml` and drifts. |
| Evaluation index (ADR-019) | Dedicated `neo4j-eval` on the hidden copy | **Reuse the live index:** not frozen (R9), and it cannot hide links. **Two eval indexes (full and hidden):** doubles the ~50-minute index time for a small gain. |
| Embedding cost (ADR-020) | Embedding cache keyed by text hash | **Re-embed every snapshot:** about 50 minutes on this CPU each time (GRA-001 measurement). **Copy vectors from the live index:** couples the eval index to the live one. |
| Link-prediction query (ADR-021) | The paragraph around the removed link | **The source note's title:** too little context for B0. **The whole source note:** dilutes the signal, and any mode would find notes it already links to. |
| Citation precision | Deterministic (cited note ∈ sources) | **Judged support:** costs a call per claim; moves to the Fact-Auditor in GRA-004. |

## 13. Requirement → test traceability (planned)

| REQ | Test | Level |
|---|---|---|
| 22 | `test_req_22_every_call_records_alias_provider_model_and_tokens_without_text` | unit |
| 23 | `test_req_23_vault_text_goes_to_the_local_alias_without_consent`, `_refused_when_no_local_alias` | unit |
| 24 | `test_req_24_excluded_note_text_is_refused` | unit |
| 21 | `test_req_21_vault_text_is_redacted_before_sending` | unit |
| 07 | `test_req_07_gateway_without_provider_raises_gateway_unavailable` | adapter (httpx mock transport) |
| 25, 26 | `test_req_25_snapshot_outside_repo_and_vault_with_manifest`, `test_req_26_run_refuses_a_changed_snapshot` | unit + fs |
| 27 | `test_req_27_repository_artifacts_contain_no_note_text` | unit |
| 28 | `test_req_28_mix_within_five_points` | unit |
| 29 | `test_req_29_generator_family_differs_from_answerer` | unit (config) |
| 30, 31 | `test_req_30_metrics_blocked_until_sample_reviewed`, `test_req_31_rejected_questions_excluded_and_rates_reported` | unit |
| 32 | `test_req_32_hidden_links_seeded_removed_and_kept_as_truth` | unit |
| 33, 05, 08 | `test_req_33_vector_mode_cites_or_abstains` | unit |
| 34 | `test_req_34_modes_share_prompt_alias_and_k` | unit |
| 35 | `test_req_35_report_per_type_and_mode` | unit |
| 36 | `test_req_36_degraded_judgment_invalidates_the_run` | unit |
| 37 | `test_req_37_judge_agreement_reported` | unit |
| 38 | `test_req_38_pipeline_runs_against_the_gateway_mock` | integration (CI job with P0 in test mode) |

## 14. Risks and open questions
- **Gemma 3 4B as judge** may be weak; judge agreement (REQ-37) exposes it. If agreement is low, `judge_golden`
  (Gemma 4 31B) needs to be allowed for `agents-p4` in P0. That is a later decision, with data.
- **Free-tier quota:** about 300 generations + 300 answers + 300 judgments per full run. Generation runs once per
  set version; answers and judgments are exact-cached in P0.
- **`smart_local` quality** (Qwen3 1.7B) is far below Gemma 4. Runs without consent are labeled with the model
  that answered, so their results are never mixed with consented runs.
- **Evaluation index time:** about 50 minutes on the first run, then cached embeddings (ADR-020).
