for delay in 35 45 55; do
    for concurrency in 2 4 8 16; do
        echo "========================================"
        echo "Running concurrency=$concurrency delay=$delay"
        echo "========================================"

        uv run tau2 run \
            --domain airline \
            --agent llm_agent \
            --agent-llm openrouter/deepseek/deepseek-v4-flash-0731 \
            --user-llm openrouter/google/gemini-3.5-flash-lite \
            --task-ids 7 \
            --num-trials 1 \
            --task-concurrency="$concurrency" \
            --reasoning-delay="$delay"
    done
done
