#!/bin/sh
# How this set was run, from agent-tpcc/: go-tpc's TPC-C database (20 warehouses,
# as reset_tpcc.sh loads it) reached through the PG* variables, as psql reaches it;
# Dory as config.json says. summarize_interference.py then wrote summary.csv and
# gotpc.jsonl next to the logs, which are not kept.
TPCC_EARLY_VALIDATION=repair MOCK_LLM=1 MOCK_LLM_DELAY=3 METHODS="dory dory-c2" \
    OUT=openai_agents/results/interference-mock3-early-20261215T141836Z sh openai_agents/run_interference.sh
python openai_agents/summarize_interference.py openai_agents/results/interference-mock3-early-20261215T141836Z
