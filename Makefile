.DEFAULT_GOAL := help
PROFILE ?= core
.PHONY: help doctor setup up down test lint fmt index watch report eval-snapshot eval-hidden eval-index eval-generate eval-review eval eval-summary readme-table ask research demo audit

help:        ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-11s %s\n", $$1, $$2}'
doctor:      ## Check prerequisites
	python scripts/doctor.py
setup:       ## Install Python dependencies (uv workspace)
	uv sync --all-packages --dev
up:          ## Start a profile: make up PROFILE=core|full
	docker compose --profile $(PROFILE) up -d
down:        ## Stop everything
	docker compose --profile core --profile full down
test:        ## Unit + contract tests
	uv run pytest -q
lint:        ## Lint (ruff + hexagonal import contracts)
	uv run ruff check .
	uv run lint-imports
fmt:         ## Format
	uv run ruff format .
index:       ## Index the whole vault once (needs `make up`)
	uv run python -m ingest full
watch:       ## Catch up, then keep the index fresh while you edit
	uv run python -m ingest watch
report:      ## List unresolved links, orphan notes and problems
	uv run python -m ingest report
eval-snapshot: ## Freeze the eligible notes outside the repo and the vault (EVAL_HOME)
	uv run python -m evaluation snapshot
eval-hidden: ## Hide 10% of the links of SNAPSHOT=<id>
	uv run python -m evaluation hidden-links --snapshot $(SNAPSHOT)
eval-index: ## Index the hidden-link copy of SNAPSHOT=<id> into neo4j-eval (make up PROFILE=eval)
	uv run python -m evaluation index --snapshot $(SNAPSHOT)
eval-generate: ## Write question set VERSION=<v> from SNAPSHOT=<id> through the gateway
	uv run python -m evaluation generate --snapshot $(SNAPSHOT) --version $(VERSION)
eval-review: ## Draw the 10% review sample of VERSION=<v>, then apply your verdicts
	uv run python -m evaluation review --version $(VERSION)
eval:        ## Score MODE=vector (default) on SNAPSHOT=<id> and VERSION=<v>
	uv run python -m evaluation run --snapshot $(SNAPSHOT) --version $(VERSION) --mode $(or $(MODE),vector)
eval-summary: ## Write docs/results/eval-summary.json from the latest valid run of each mode (B0, B2, B3)
	uv run python -m evaluation summary
readme-table: ## Write the evaluation table of the README from docs/results/eval-summary.json
	uv run python scripts/readme_table.py
ask:         ## Ask Q="question" [MODE=...]; approve the note in the terminal (needs `make up`)
	uv run python -m agents ask "$(Q)" $(if $(MODE),--mode $(MODE))
research:    ## Research Q="topic" [MODE=...] in the vault and on the web; approve in the terminal (needs `make up`)
	uv run python -m agents research "$(Q)" $(if $(MODE),--mode $(MODE))
demo:        ## Index demo/vault in neo4j-test, run one ask and one research (needs `make up`); decide with scripts/demo.py resume
	docker compose --profile test up -d neo4j-test
	uv run python scripts/demo.py
audit:       ## Implemented in a later milestone (PLAN.md §13)
	@echo "'$@' arrives in a later milestone — see PLAN.md §13"; exit 1
