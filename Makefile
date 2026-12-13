.DEFAULT_GOAL := help
SHELL := /bin/bash

LANGFUSE_VERSION ?= v3.227.1
LANGFUSE_DIR := observability/langfuse
STACK ?= postgres
# Live targets read provider keys from the repo-root .env (git-ignored) when it exists.
ENV_FILE := $(if $(wildcard .env),--env-file ../.env,)

help: ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

install: ## Install API and UI dependencies
	cd api && uv sync
	cd ui && npm ci

up: ## Start LocalStack, API and UI (needs LOCALSTACK_AUTH_TOKEN in .env)
	docker compose up --build -d
	@echo "UI: http://localhost:3001  API: http://localhost:8000/ready"

down: ## Stop the stack
	docker compose down

dev-api: ## Run the API with reload on :8000
	cd api && uv run uvicorn infrapilot.main:app --reload --port 8000

dev-ui: ## Run the UI dev server on :3001
	cd ui && npm run dev

test-e2e: ## Playwright approve-flow test (API mocked)
	cd ui && npx playwright install chromium && npm run test:e2e

test: ## Unit tests (no terraform needed)
	cd api && uv run pytest -m "not integration"

test-integration: ## Plan every stack in a temp dir (needs terraform)
	cd api && uv run pytest -m integration

eval: ## Offline eval suite with threshold gate (no key needed)
	cd api && uv run python -m infrapilot.evals.run

eval-model: ## Offline eval with the fine-tuned intent model (needs make train export)
	cd api && uv run python -m infrapilot.evals.run --classifier model

eval-live: ## Eval against the real LLM (needs a provider key)
	cd api && uv run $(ENV_FILE) python -m infrapilot.evals.run --mode live

eval-live-model: ## Live eval with the fine-tuned classifier (needs a key and make fetch-model)
	cd api && uv run $(ENV_FILE) --extra intent python -m infrapilot.evals.run --mode live --classifier model

eval-judge: ## Validate the summary judge against hand labels (needs a key)
	cd api && uv run $(ENV_FILE) python -m infrapilot.evals.judge

lint: ## Lint and format-check everything
	cd api && uv run ruff check . && uv run ruff format --check .
	terraform fmt -check -recursive infra
	cd ui && npm run typecheck

fmt: ## Auto-format Python and Terraform
	cd api && uv run ruff format . && uv run ruff check --fix .
	terraform fmt -recursive infra

plan: ## terraform plan for STACK (default postgres) with its example tfvars
	cd infra/stacks/$(STACK) && terraform init -input=false && \
		terraform plan -input=false -var-file=example.tfvars.json

langfuse-up: ## Start self-hosted Langfuse on :3000 from its upstream compose file
	mkdir -p $(LANGFUSE_DIR)
	curl -fsSL https://raw.githubusercontent.com/langfuse/langfuse/$(LANGFUSE_VERSION)/docker-compose.yml \
		-o $(LANGFUSE_DIR)/docker-compose.yml
	docker compose -p langfuse $(if $(wildcard .env),--env-file .env,) -f $(LANGFUSE_DIR)/docker-compose.yml up -d
	@echo "Langfuse: http://localhost:3000"

langfuse-down: ## Stop Langfuse
	docker compose -p langfuse -f $(LANGFUSE_DIR)/docker-compose.yml down

.PHONY: eval-live-model fetch-model eval-model help install up down dev-api dev-ui test test-e2e test-integration lint fmt plan langfuse-up langfuse-down ml-install data train export eval-intent eval-intent-llm test-ml

ml-install: ## Install the ML environment (torch, transformers; kept out of the API)
	cd ml && uv sync

data: ## Rebuild the intent dataset and its 80/20 split (deterministic)
	cd ml/data && python3 build_dataset.py

train: ## Fine-tune DistilBERT on ml/data/train.jsonl -> ml/artifacts/distilbert-intent
	cd ml && uv run python train.py

fetch-model: ## Download the published intent model (ONNX) into ml/artifacts/intent-onnx
	scripts/fetch_model.sh

export: ## Export to ONNX -> ml/artifacts/intent-onnx (the API loads this if present)
	cd ml && uv run python export.py

eval-intent: ## Test-set metrics, confusion matrix and CPU latency into ml/reports
	cd ml && uv run python evaluate.py

eval-intent-llm: ## LLM-only few-shot baseline (needs GEMINI_API_KEY)
	cd ml && uv run $(ENV_FILE) python llm_baseline.py

test-ml: ## ML unit tests
	cd ml && uv run pytest -q
