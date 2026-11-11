for k in 3; do
    for concurrency in 5 10 15 20; do
        echo "Running k=$k concurrency=$concurrency"

        .venv/bin/python dbos_agent_multi_nocc_thread.py \
            --k "$k" \
            --concurrency "$concurrency"
    done
done
~   
