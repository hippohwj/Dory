# go-tpc-open: go-tpc's TPC-C with an open loop

pingcap/go-tpc (commit 24ca171, its master of 2026-11-21) with one flag more on
`tpcc run`, `--arrival-rate R`. Upstream go-tpc is a closed loop: each of the
`-T` threads runs its next transaction when its last one ends, so when the
database slows down, fewer transactions are sent. With `--arrival-rate R` the
transactions are sent at a fixed rate instead, R a second, one every 1/R
seconds from the start, whatever the database does.

- The `-T` threads are the connections that serve the arrivals. A free thread
  takes the oldest waiting arrival; while all are busy, arrivals wait in a
  queue (nothing is dropped).
- Which transaction an arrival runs is drawn as in the closed loop
  (`--weight`, default 45/43/4/4/4).
- `--time` stops the arrivals. A transaction running then ends as in the
  closed loop; arrivals still in the queue are reported as unfinished.
- `--count N` sends N arrivals; the run ends when the last one is done.
- `--wait` (TPC-C's keying and think times) cannot be combined with it, and
  only `tpcc run` takes it. `--arrival-rate 0` (the default) is upstream's
  closed loop, unchanged.

## Build

```sh
sh build.sh [OUT]          # writes ./go-tpc-open, or OUT
```

It clones go-tpc at the commit, applies `open-loop.patch`, runs the patch's
tests and builds a static binary the way upstream's Makefile does. It needs
git and Go 1.25, or Docker (then the `golang:1.25` image is used).

## Run

```sh
go-tpc-open tpcc run -d postgres -H HOST -P PORT -U USER -D tpcc \
    --conn-params sslmode=disable --warehouses 20 \
    -T 32 --arrival-rate 1600 --time 120s --ignore-error --interval 1s
```

The password goes in `-p` or in `GO_TPC_PASSWORD`. Choose `-T` so that the
threads can serve the rate: with transactions of t seconds, R x t threads are
busy on average.

## Output

go-tpc's own lines are unchanged (`[Current]` every `--interval`, `[Summary]`
and `tpmC` at the end); their times are each transaction's time from its
start. The open loop adds, in the same format:

| Operation | What it measures |
|---|---|
| `QUEUE_WAIT` | from an arrival to its start |
| `RESPONSE` | from an arrival to its end, every transaction type together (`RESPONSE_ERR`: those that failed) |
| `OPEN_LOOP` (interval) | arrivals and starts in the interval, the queue and the running transactions at its end, the dispatcher's largest lag |
| `OPEN_LOOP` (summary) | the rate, arrived, started, done, unfinished (arrived and never started), the largest lag |

For example, 2 threads at 2000 a second for 10 s on one warehouse:

```
[Summary] RESPONSE - Takes(s): 10.0, Count: 17718, TPM: 106396.6, ..., Avg(ms): 601.8, 50th(ms): 595.6, ..., 95th(ms): 1098.9, ...
[Summary] OPEN_LOOP - Takes(s): 10.0, Rate: 2000.0, Arrived: 20000, Started: 17720, Done: 17718, Unfinished: 2280, Lag max(ms): 1.0
```

Started minus done are the transactions that `--time` cut short; go-tpc's own
lines count them as errors, as in the closed loop.

## Files

- `open-loop.patch`: the change, against go-tpc 24ca171: `cmd/go-tpc/open_loop.go`
  (the dispatcher, the threads and the lines above) with its tests
  (`open_loop_test.go`, no database), the flag in `main.go`, and a few lines in
  `misc.go` and `tpcc.go` that choose the open loop.
- `build.sh`: the build.
