# Tasks — GRA-002 (M2): evaluation harness and baseline B0

**Inputs:** `requirements.md` (spec gate 2026-11-25), `design.md` (design gate 2026-11-25).

## Rules for every task
- Tests first (red → green), at the seams of design §13. Requirement tests use those names.
- Touch only the files listed. If another file is needed, stop and report it as `blocked`.
- Diff under 400 lines including tests. `requirements.md` is never edited during apply.
- Done means `uv run pytest -q --cov`, `uv run ruff check .` and `uv run lint-imports` all pass. Docker tasks also pass
  `uv run pytest -m integration -q` against `neo4j-test`.
- One local commit per task; no push.

Paths: `core/` = `packages/researchcore/src/researchcore/`, `adapters/` = `packages/researchadapters/src/researchadapters/`,
`eval-svc/` = `services/evaluation/src/evaluation/`.

## Order

```
T1 ─► T2 ─► T3 (P0 repo) ─► T4 ─► T5 ─► T6 ─► T7 ─► T8 ─► T9
```

### T1 · LLM port and the P0 adapter
**REQ:** 07, 22 (adapter part) · **Estimate:** ~300
- `core/ports.py` (M): `LLM`, `Completion`.
- `core/testing/fakes.py` (M): `ScriptedLLM`, which returns queued completions and records every call.
- `adapters/gateway_llm.py` (A): `GatewayLLM(url, key, timeout)`, `GatewayUnavailable`. It reads
  `X-Gateway-Provider` and `X-Gateway-Degraded`, and treats `mock` as degraded.
- `adapters-tests/test_gateway_llm.py` (A): httpx `MockTransport` cases. Test: `test_req_07_gateway_without_provider_raises_gateway_unavailable`.
- `packages/researchadapters/pyproject.toml` (M): `httpx`.

### T2 · Cloud policy, redactor and the vault-aware client
**REQ:** 21, 22, 23, 24 · **Estimate:** ~320
- `core/llm/__init__.py`, `policy.py`, `redact.py`, `client.py` (A).
- `core-tests/test_llm_client.py` (A), with the four requirement tests from design §13.

### T3 · P0: `smart_local` alias and the `X-Gateway-Degraded` header (llm-gateway repository)
**REQ:** 23, 36 (enablers) · **Estimate:** ~120 in P0
- `config/routes.yaml` (M): `smart_local` → Ollama `qwen3:1.7b`, then mock (degraded).
- `config/clients.example.yaml` (M): `agents-p4` is allowed `smart_local`.
- `src/llm_gateway/api/chat.py` (M): `X-Gateway-Degraded: true|false` on every success path (fresh answer,
  singleflight and cache hit).
- P0 tests for the header and the alias.
- Shown to the supervisor before its commit in the P0 repository.

### T4 · Embedding cache, the snapshot and the evaluation database
**REQ:** 25, 26, 27 · **Estimate:** ~360
- `adapters/caching_embedder.py` (A); `core/eval/__init__.py`, `core/eval/snapshot.py` (A); `adapters/fs_snapshot.py` (A).
- `core/ports.py` (M): `Snapshotter`.
- `docker-compose.yml` (M): `neo4j-eval` (profile `eval`, port 7689).
- Tests: `test_req_25_*`, `test_req_26_*`, `test_req_27_*`, and the embedding cache's hit/miss counts.

### T5 · Hidden links and the `evaluation` service skeleton
**REQ:** 32 · **Estimate:** ~380
- `core/eval/hidden_links.py` (A).
- `services/evaluation/` (A): `pyproject.toml`, `settings.py` (with the `EVAL_HOME` guard), `wiring.py`, and
  `__main__.py` with `snapshot`, `hidden-links` and `index`.
- Root `pyproject.toml` (M): workspace member, test path, import-linter contract. `.env.example` (M).
- Tests: `test_req_32_*`, settings, CLI with fakes.

### T6 · Question sets and the hand review
**REQ:** 28, 29, 30, 31 · **Estimate:** ~400
- `core/eval/questions.py` (A): model, prompts and schemas per type, generation with `VaultAwareLLM`, mix check,
  stratified sample, applying reviews.
- `eval-svc/__main__.py` (M): `generate`, `review`.
- Tests: `test_req_28_*` to `test_req_31_*` with `ScriptedLLM`.

### T7 · Vector retrieval and the shared answerer
**REQ:** 05, 08, 33, 34 · **Estimate:** ~300
- `core/retrieval/__init__.py`, `vector.py`; `core/answering/__init__.py`, `prompt.py`, `answerer.py` (A).
- Tests: `test_req_33_*`, `test_req_34_*`.

### T8 · Metrics, the evaluation run and the results
**REQ:** 35, 36, 37 · **Estimate:** ~400
- `core/eval/metrics.py`, `core/eval/run.py` (A); `adapters/results_fs.py` (A), with MLflow only when configured.
- `eval-svc/__main__.py` (M): `run`.
- Tests: `test_req_35_*` to `test_req_37_*`.

### T9 · Fixture vault, CI on the gateway mock, `make eval`
**REQ:** 38 · **Estimate:** ~250
- `eval/fixtures/vault/` (A): about 15 synthetic notes, plus a fixture question set.
- `tests/integration/test_req_38_pipeline_on_gateway_mock.py` (A).
- `.github/workflows/ci.yml` (M): an `eval-mock` job that starts P0 in test mode.
- `Makefile` (M): `eval` runs the whole chain.
- `CLAUDE.md` (M).

---

After T9: **verify** writes `review.md`, then **archive**.
