#!/usr/bin/env bash
# Codespaces, once when created: zstd for the Ollama download, then the normal `make setup`
# (Ollama into ./ollama, the models, the doc index of the example docs, the tests).
set -e
cd "$(dirname "$0")/.."
command -v zstd >/dev/null || { sudo apt-get update -qq && sudo apt-get install -y -qq zstd; }
[ -f .env ] || cp .env.example .env
make setup
