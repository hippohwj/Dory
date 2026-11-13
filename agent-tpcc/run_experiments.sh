#!/bin/bash

for repeat in 1 2 3 4 5; do
    for skewness in 0.0 0.5 1.0 1.2 1.5 2.0; do
        for concurrency in 20; do

            echo "Repeat=$repeat concurrency=$concurrency skewness=$skewness"

            # No CC
            .venv/bin/python dbos_agent_multi_nocc_thread.py \
                --k 3 \
                --concurrency "$concurrency" \
                --skewness "$skewness"

            # PostgreSQL SERIALIZABLE
            .venv/bin/python dbos_agent_multi_baseline_thread.py \
                --k 3 \
                --concurrency "$concurrency" \
                --skewness "$skewness"

            # Dory
            PYTHONPATH=../dory-dbos:../dory-core \
                .venv/bin/python mini_dory_agent1.py \
                    --k 3 \
                    --concurrency "$concurrency" \
                    --skewness "$skewness"

        done
    done
done
