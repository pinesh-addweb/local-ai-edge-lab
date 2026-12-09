#!/usr/bin/env bash
# Codespaces, once when created: zstd for the Ollama download, then the normal `make setup`
# (Ollama into ./ollama, the models, the doc index of the example docs, the tests).
set -e
cd "$(dirname "$0")/.."
if ! command -v zstd >/dev/null; then
  # the base image ships a Yarn package source whose signing key has expired: apt-get update fails on it
  sudo rm -f /etc/apt/sources.list.d/yarn.list
  sudo apt-get update -qq || true
  sudo apt-get install -y -qq zstd
fi
[ -f .env ] || cp .env.example .env
make setup
