#!/bin/bash

export PYTHONPATH=../dory-dbos:../dory-core

for skew in 0 1.2 2; do

    echo "===== Dolt Branch + LLM: skewness=$skew ====="

    .venv/bin/python -u dolt_multi_agent.py \
        --k 3 \
        --concurrency 10 \
        --skewness "$skew"

    echo "===== Dolt + Dory: skewness=$skew ====="

    .venv/bin/python -u mini_dory_agent_dolt.py \
        --k 3 \
        --concurrency 10 \
        --skewness "$skew"

done
