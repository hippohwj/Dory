# go-tpc-open: go-tpc's TPC-C with an open loop

pingcap/go-tpc (commit 24ca171, its master of 2026-11-21) with one flag more on
`tpcc run`, `--arrival-rate R`. Upstream go-tpc is a closed loop: each of the
`-T` threads runs its next transaction when its last one ends, so when the
database slows down, fewer transactions are sent. With `--arrival-rate R` the
transactions are sent at a fixed rate instead, R a second, one every 1/R
seconds from the start, whatever the database does. It also runs on SQL
Server (below).

- The `-T` threads are the connections that serve the arrivals. A free thread
  takes the oldest waiting arrival; while all are busy, arrivals wait in a
  queue (nothing is dropped).
- Which transaction an arrival runs is drawn as in the closed loop
  (`--weight`, default 45/43/4/4/4).
- `--time` stops the arrivals. A transaction running then fails and is rolled
  back as a whole; arrivals still in the queue are reported as unfinished.
  Upstream go-tpc runs a transaction's statements on the connection, not on
  the transaction, so when `--time` ends the run, database/sql rolls the
  transaction back from another goroutine and the statements still to come
  each commit on their own, leaving half a New-Order in the database (its
  stock updates, or its order lines without the order). Here a transaction
  begins with a context that `--time` does not end; only its commit or its
  rollback ends it. This applies to the closed loop too.
- `--count N` sends N arrivals; the run ends when the last one is done.
- `--wait` (TPC-C's keying and think times) cannot be combined with it, and
  only `tpcc run` takes it. `--arrival-rate 0` (the default) is upstream's
  closed loop, unchanged.

## Build

```sh
sh build.sh [OUT]          # writes ./go-tpc-open, or OUT
```

It clones go-tpc at the commit, applies `open-loop.patch`,
`sqlserver.patch` and `txn-timeout.patch`, runs their tests and builds a static binary the way upstream's Makefile does. It needs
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

## SQL Server

`-d mssql` runs it on SQL Server (Microsoft's go-mssqldb driver; `-P` the
port, TLS settings in `--conn-params`, e.g. `encrypt=disable` for a local
server). The statements are go-tpc's, rewritten for T-SQL when they are
prepared: `TOP 1` for `LIMIT 1`, an OR of equalities for a row-value `IN`
(the same parameters in the same order), an update lock (`WITH (UPDLOCK)`)
for `FOR UPDATE`, `OPTION (LOOP JOIN, FORCE ORDER)` for Stock-Level's TiDB
hint for an index nested-loop join (a comment to SQL Server), and
`@p1, @p2, ...` for `?`. The hint keeps Stock-Level's plan as the statement
lists its tables (the district's latest order lines, each item looked up in
stock by its key). Without it SQL Server may plan Stock-Level as a scan of the
warehouse's stock whenever statistics change, and under locking such a scan
holds the whole range and stops that warehouse's New-Orders.

- `tpcc prepare --mssql-tables disk` (the default) makes disk-based tables;
  SQL Server keeps every level on them with locks (`--isolation 2` READ
  COMMITTED, `--isolation 6` SERIALIZABLE, which holds read locks to the
  commit).
- `tpcc prepare --mssql-tables memory` makes memory-optimized tables (the
  database needs a filegroup for memory-optimized data): each table is
  `<name>_m`, behind a view `<name>` that reads it `WITH (SERIALIZABLE)`, the
  only way SQL Server gives such tables SERIALIZABLE in an interpreted
  transaction, whose own level must stay below REPEATABLE READ; run them with
  `--isolation 2`. SQL Server takes no update lock on such tables, so
  `FOR UPDATE` is left out there; conflicts are found optimistically (a write
  to a row written since the transaction began fails at once, a changed read
  fails the commit). `tpcc run` reads the kind of tables from the database.
- Both kinds have the same columns: `history` gets a key of its own, `h_id`
  (an identity), since a memory-optimized table needs an index; `c_last`, the
  one string go-tpc searches by, is `NVARCHAR`, the type the driver sends a
  string as. A load's `INSERT` takes at most 1000 rows, SQL Server's limit.
  Use `--no-check` with `prepare` (go-tpc's checks are not ported).

On SQL Server, Payment updates the warehouse row before the district row, as
the specification's profile (Clause 2.5.2.2) and its sample program (Appendix
A.2) have it; upstream go-tpc does the district first. New-Order reads the
warehouse and then locks the district, so with upstream's order the two take
their locks in opposite orders and deadlock under SERIALIZABLE (New-Order's
read lock on the warehouse row is held to the commit). The specification
leaves the order of the operations to the sponsor (Clause 2.3.1); the reads,
the writes and the results are the same. Other databases keep upstream's order.

`tpcc run --retries N` runs a transaction the database gave up for a
conflict (a deadlock victim, a serialization failure, the optimistic checks
of memory-optimized tables) again, with the same inputs, up to N times (0, the
default, as upstream); each failed try is measured as `RETRY`. Without it a
conflict is an error, as in upstream go-tpc.

## A time limit a transaction

`tpcc run --txn-timeout D` (on every database) gives each transaction D from
its start, its retries included; the time it waited in the open loop's queue
does not count. Past it the statement running is cancelled and the
transaction rolled back; it is an error, measured as `TIMEOUT` too, and not
run again. A transaction that reaches its commit within D commits. 0, the
default, sets no limit, as upstream.

## Output

go-tpc's own lines are unchanged (`[Current]` every `--interval`, `[Summary]`
and `tpmC` at the end); their times are each transaction's time from its
start. The open loop adds, in the same format:

| Operation | What it measures |
|---|---|
| `QUEUE_WAIT` | from an arrival to its start |
| `RESPONSE` | from an arrival to its end, every transaction type together (`RESPONSE_ERR`: those that failed) |
| `TIMEOUT` | the transactions `--txn-timeout` ended (they are errors too) |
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
  (`open_loop_test.go`, no database), the flag in `main.go`, a few lines in
  `misc.go` and `tpcc.go` that choose the open loop, and the transactions'
  context in `tpcc/workload.go` (`beginTx`).
- `sqlserver.patch`, applied after it: the `mssql` driver (`main.go`,
  `tpcc.go`, `go.mod`), `tpcc/mssql.go` (the rewriting, the DDL of both kinds
  of tables, which errors are conflicts) with its tests (`mssql_test.go`, no
  database), `--retries` (`workload.go`), the loader's batch size (`load.go`,
  `pkg/sink/sql.go`), and the transactions' errors wrapped with `%w`, so that
  the driver's error is found under them.
- `txn-timeout.patch`, applied last: `--txn-timeout` (`tpcc.go`,
  `workload.go`).
- `build.sh`: the build.
