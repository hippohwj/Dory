#!/usr/bin/env bash
set -euo pipefail

# Official τ²/τ³-style benchmark repository currently recommended over legacy tau-bench.
git clone https://github.com/sierra-research/tau2-bench.git external/tau2-bench
cd external/tau2-bench
uv sync
cp -n .env.example .env || true

echo "Installed. Edit external/tau2-bench/.env with your provider API key."
echo "Smoke test: uv run tau2 run --domain airline --agent llm_agent --agent-llm openai/gpt-4.1 --num-tasks 1 --num-trials 1"
