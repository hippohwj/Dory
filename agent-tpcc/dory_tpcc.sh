
for skewness in 0.0 0.5 1.0 1.2 1.5 2.0; do
    for concurrency in 20; do
        echo "Running k=3 concurrency=$concurrency skewness=$skewness"

        PYTHONPATH=../dory-dbos:../dory-core \
            .venv/bin/python mini_dory_agent1.py \
                --k 3 \
                --concurrency "$concurrency" \
                --skewness "$skewness"
    done
done
