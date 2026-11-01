# The design doc's quick check on fixture version 4

long-ssi, 4 workers x 4 requests, hotspot:0, d = 0.1 s, seed 0, fixture
version 4, client beside the server (the command of
`task8-v1-quick-colocated`).

Valid, all 16 booked; 2 serialization failures (18 attempts for 16
requests), one retried to the same results. On fixture version 1: 28, all
retried to the same results.
