# AI Edge Lab: run `make help` for all commands.
SHELL := /bin/bash
.DEFAULT_GOAL := help

help: ## Show all commands
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36mmake %-12s\033[0m %s\n", $$1, $$2}'

setup: ## First-time setup after clone: .env, Ollama, models, doc index, tests
	@bash scripts/setup.sh

start: ## Start Ollama + chat/ESP32 server (http://localhost:8080)
	@bash scripts/lab.sh start

stop: ## Stop what `make start` started
	@bash scripts/lab.sh stop

restart: ## Restart (after editing .env)
	@bash scripts/lab.sh restart

status: ## Show running services, models in RAM, doc index
	@bash scripts/lab.sh status

logs: ## Follow logs (.run/*.log)
	@bash scripts/lab.sh logs

models: ## Download the models listed in MODELS / EMBED_MODEL (.env)
	@SKIP_INDEX=1 bash scripts/setup.sh

index: ## (Re)build the doc index from RAG_DOCS (.env) or ./docs
	@source scripts/lib.sh && python3 pi-server/rag.py index

search: ## Show best doc chunks:  make search Q="wifi password"
	@source scripts/lib.sh && python3 pi-server/rag.py search "$(Q)"

ask: ## Answer from your docs:  make ask Q="How do we deploy?"
	@source scripts/lib.sh && python3 pi-server/rag.py ask "$(Q)"

chat: ## Chat in the terminal with MODEL (.env)
	@source scripts/lib.sh && "$$OLLAMA_BIN" run "$$MODEL" --verbose

test: ## Offline unit tests (no Ollama needed)
	@python3 -m unittest discover -s tests -v

smoke: ## End-to-end test against running services (make start first)
	@bash scripts/smoke_test.sh

compare: ## Live: same question to each model, answers stream + speed/RAM  (make compare Q="..." [COMPARE_MODELS="a b"] [DOCS=0])
	@source scripts/lib.sh && python3 scripts/compare.py "$(Q)"

fit: ## Best model for YOUR docs on THIS machine → .env  (DOCS=path N=20 PULL=1 CLEAN=1 FIT_MODELS="a b")
	@source scripts/lib.sh && { ollama_up || bash scripts/lab.sh ollama; } && python3 scripts/fit.py $(if $(DOCS),--docs "$(DOCS)") $(if $(N),-n $(N)) $(if $(PULL),--pull) $(if $(CLEAN),--clean) $(if $(FIT_MODELS),--models "$(FIT_MODELS)")

eval: ## Accuracy+speed+RAM test of models on your docs  (EVAL_MODELS="a b" EVAL=tests/eval/x.json)
	@source scripts/lib.sh && python3 scripts/eval_models.py -m "$${EVAL_MODELS:-$$MODELS}" $(if $(EVAL),-e $(EVAL),$$(ls tests/eval/*.json tests/eval/private/*.json 2>/dev/null | sed 's/^/-e /'))

bench: ## Speed benchmark → results/*.csv  (BENCH_MODELS="a b" make bench)
	@bash scripts/bench.sh

check: ## System check: RAM, CPU, temperature, what model size fits
	@bash scripts/check_system.sh

docker-up: ## Home server in Docker (AI only; see home-server/README.md)
	@cd home-server && { [ -f .env ] || cp .env.example .env; } && docker compose up -d && docker compose ps

docker-down: ## Stop the Docker home server
	@cd home-server && docker compose --profile all down

clean: ## Remove generated files (.run/, index, caches): keeps models, Ollama, .env
	rm -rf .run rag-index.json pi-server/__pycache__ tests/__pycache__

demo: ## Fill empty books with a month of made-up data + 3 demo users (logins in .run/demo-logins.txt)
	@source scripts/lib.sh && python3 scripts/demo_data.py

usecases: ## Run every use case in tests/USECASES.md against the real server (no AI model needed)
	@python3 -W ignore tests/test_usecases.py 2>&1 | grep -E '^[A-Z][0-9]+ |^Ran|^OK|^FAILED|Error'

model-data: ## Build fine-tune data → model/data/out  (SKILLS=books,formula SCALE=0.2)
	@python3 model/data/build_dataset.py $(if $(SKILLS),--skills $(SKILLS)) $(if $(SCALE),--scale $(SCALE))

model-eval: ## Base vs our fine-tuned model on held-out data, via Ollama  (LIMIT=20)
	@source scripts/lib.sh && { ollama_up || bash scripts/lab.sh ollama; } && python3 model/eval/compare.py $(if $(LIMIT),--limit $(LIMIT))

model-install: ## Load a downloaded GGUF into Ollama  (GGUF_DIR=folder with .gguf + Modelfile)
	@source scripts/lib.sh && cd "$${GGUF_DIR:-model/outputs/edge-lab-1.7b}" && "$$OLLAMA_BIN" create edge-lab-1.7b -f Modelfile

model-publish: ## Publish to Hugging Face + Ollama (only after a passing model-eval; HF_TOKEN in env)
	@python3 model/publish/push_hf.py && bash model/publish/push_ollama.sh

.PHONY: help setup start stop restart status logs models index search ask chat test smoke compare fit eval bench check docker-up docker-down clean demo usecases model-data model-eval model-install model-publish
