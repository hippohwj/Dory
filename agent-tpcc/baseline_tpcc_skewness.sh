
for skewness in 0.0 0.5 1.0 1.2 1.5 2.0; do
    for concurrency in 5 10 15 20; do
        echo "Running k=3 concurrency=$concurrency skewness=$skewness"

        .venv/bin/python dbos_agent_multi_baseline_thread.py \
            --k 3 \
            --concurrency "$concurrency" \
            --skewness "$skewness"
    done
done
