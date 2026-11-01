# The design doc's quick check on fixture version 1

long-ssi, 4 workers x 4 requests, hotspot:0, d = 0.1 s, seed 0, at commit
33bdcd7 (fixture version 1), client beside the server:

    python -m premise_bench.task8_compare run --methods long-ssi \
        --workers 4 --policies hotspot:0 --reasoning-seconds 0.1 --seeds 0 --output ...

Valid, all 16 booked; 28 serialization failures, all retried to the same
results (44 attempts for 16 requests). `task8-v4-quick-colocated` is the
same check on fixture version 4.
