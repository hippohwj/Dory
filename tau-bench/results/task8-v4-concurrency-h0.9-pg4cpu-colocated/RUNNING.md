# What fixture version 4 changes, and how to run this sweep

## What fixture version 4 changes

Every business transaction of task 8 is SERIALIZABLE. PostgreSQL's SSI
tracks reads with predicate locks (SIReadLock) whose granularity is coarse:
a sequential scan locks the whole table, a btree index scan locks the leaf
pages it visits (the whole index while it is empty), and more than
`max_pred_locks_per_page` (2) row locks on one heap page become a lock on
that page. A write into anything another serializable transaction holds
such a lock on is a read/write dependency, and enough of them abort one of
the transactions with 40001. On db.json's schema (fixture version 1) the
160 requests of a run conflicted with each other through such locks even
when they shared no row: long-ssi at 40 workers, hotspot:0, took 691 s,
and 2574 of its 2624 serialization failures retried to the same results.

`task8_common.PHYSICAL_DESIGN` removes those conflicts with indexes and
storage parameters only. Tables, columns, constraints, rows and the task
code are as in version 1. Each change, the lock it removes, and why every
booking met that lock:

| change | what conflicted before |
|---|---|
| hash index on `reservations(user_id)` | get_user_details looks reservations up by user_id: without an index a sequential scan, a lock on the whole table, and every booking inserts a reservation. A btree would put the 160 adjacent customer IDs on one or two leaf pages. |
| hash index on `reservations(reservation_id)` | inserting a reservation's flights, passengers and payments checks their foreign key, a lookup of the new reservation ID in reservations that takes predicate locks too; through the primary key that is the one leaf page all 160 booking IDs go to, and every booking inserts into it. The planner prefers the hash index, with or without statistics. |
| `flight_dates` fillfactor 30 | every booking updates its flight_dates row; with free space on the page the update is HOT and adds no index entries for readers' index page locks to conflict with. |
| `CLUSTER flight_dates USING flight_dates_pkey` | a search reads a date's three flights; inserted together they shared a heap page with about 28 other dates, so the third row lock became a lock on that page. Clustered by (flight_number, date) they sit on three pages. |
| hash index on `booking_audit(booking_id)` | every booking looks its booking ID up (the idempotency check) and then inserts it; the unique btree on booking_id is one leaf page (the whole index while the table is empty). The btree stays for the constraint and, read by nobody, holds no predicate locks. |
| `booking_audit` with `autovacuum_enabled = false`, `vacuum_truncate = false` | analyzed, the planner prefers the unique btree for the lookup again; vacuumed down to no pages, it plans a sequential scan. |
| every hash index split into 1024 buckets or more | a booking's insert into a bucket page conflicts with every transaction holding a read lock on it, and in long-ssi about 80 transactions hold such locks at once (a committed transaction's locks stay while the transactions that overlapped it run). CREATE INDEX sizes a hash index for the rows the table holds (2 buckets for the empty booking_audit, 64 for reservations), so rows inserted in a savepoint and rolled back split each index into `HASH_BUCKETS` (1024) or more buckets; after the fixtures commit, `VACUUM_AFTER_FIXTURES` removes them. |

Results of the change (40 workers, d = 1 s, seed 0, the runner beside the
server; the runs' records are in commit 278255a, under `tau-bench/results/`):

- long-ssi at hotspot:0: 691 s on version 1, 40 s on version 4
  (`task8-v1-w40-longssi-colocated`, `task8-v4-w40-colocated`).
- At private, where no two requests share a row, long-ssi takes as long as
  plain: 21.9 s against 22.2 s, with 6 serialization failures
  (`task8-v4-w40-colocated`).
- With booking_audit's hash index left at two buckets, long-ssi at private
  met 90 false conflicts against 5 (`task8-v4-booking-audit-presize-ab-colocated`).
- Per-object lock sampling found the foreign-key lookup and the bucket
  counts (`task8-v3-w40-longssi-private-colocated`).

`tests/test_task8.py::test_physical_design` checks the indexes, the bucket
counts, the storage parameters and the plans of the lookups (the
foreign-key lookup included). `FIXTURE_VERSION` is 4; `build-template`
rebuilds a template of another version.

## How to run this sweep

### Requirements

- PostgreSQL 16 or later, with max_connections leaving at least
  2 x (40 + 5) + 10 = 100 connections free (200 leaves headroom), and a
  role that can create databases.
- Python 3.12, and the psqlODBC driver registered as `PostgreSQL Unicode`
  (`odbcinst -q -d` lists it; check-env checks it).
- From the repository root:

      pip install -e dory-core -e dory-dbos -e tau-bench/external/tau2-bench \
          pyodbc mysql-connector-python pytest

### Environment

Run everything from `tau-bench/`:

    export TAU2_DB_BACKEND=postgres
    export TAU2_POSTGRES_HOST=<host> TAU2_POSTGRES_PORT=<port>
    export TAU2_POSTGRES_USER=<role> TAU2_POSTGRES_PASSWORD=<password>
    export TAU2_POSTGRES_MAINTENANCE_DATABASE=postgres
    export TAU2_POSTGRES_ODBC_DRIVER='PostgreSQL Unicode'
    export PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core

### Check, build, test

    python -m premise_bench.task8_common check-env       # every line PASS
    python -m premise_bench.task8_common build-template  # fixture version 4

Each task 8 test file runs in a pytest process of its own (the method
modules configure DBOS when imported):

    for f in tests/test_task8*.py; do python -m pytest -q "$f"; done

### Put the client and PostgreSQL on the same 4 CPUs

Choose 4 logical CPUs on 4 different physical cores of one NUMA node
(`lscpu -e` shows each CPU's core and node). The examples use CPUs 0-3 and
node 0.

PostgreSQL: give its processes the CPUs before the run, and give them
back afterwards. In a Docker container:

    docker update --cpuset-cpus 0-3 --cpuset-mems 0 <container>
    # afterwards: docker update --cpuset-cpus <all CPUs> --cpuset-mems <all nodes> <container>

Run directly on the machine, the postmaster's CPUs can be set with
`taskset -a -c 0-3 -p <postmaster pid>` before the run opens its
connections (not used for these runs). Backends forked later inherit the
postmaster's CPUs; check one with `grep Cpus_allowed_list /proc/<pid>/status`.

The client: start the runner (and the lock sampler) inside a cpuset; the
processes they start inherit it. With cgroup v1:

    G=/sys/fs/cgroup/cpuset/task8-client
    sudo mkdir $G
    echo 0-3 | sudo tee $G/cpuset.cpus
    echo 0 | sudo tee $G/cpuset.mems
    sudo chown -R $(id -u):$(id -g) $G
    # in the shell that will start the run:
    echo $$ > $G/cgroup.procs
    # afterwards, once it is empty: sudo rmdir $G

With cgroup v2, `systemd-run --scope -p AllowedCPUs=0-3 <command>` does
the same where the cpuset controller is available to the manager that runs
it, and `taskset -c 0-3 <command>` gives the same CPU placement without a
cgroup; these runs used neither.

### Run

In the confined shell, the lock sampler in the background and the runner
(about 50 minutes; most of it long-ssi at 30 and 40 workers):

    OUT=results/task8-v4-concurrency-h0.9-pg4cpu-colocated
    python -m premise_bench.task8_locks sample --output $OUT/locks.jsonl &
    python -m premise_bench.task8_compare run --methods long-ssi,dory,dory-facts \
        --workers 1,10,20,30,40 --policies hotspot:0.9 --reasoning-seconds 1 --seeds 0 \
        --output $OUT
    kill %1

The runner resets the business database from the template before every
run, and gives every run a DBOS system database of its own. `summary.md`
and `sweep.csv` have the metrics. `runs.jsonl` says whether each run is
valid: a record for every request and none failed or timed out, the DBOS
system database's workflows as expected, the business check passed, no
inconsistent booking (long-ssi, dory, dory-facts), pool waits at most 1% of
the requests' latency, and the run's manifest the one given.
`python -m premise_bench.task8_locks summarize $OUT/locks.jsonl`
summarizes the lock samples. Of this sweep's output, git keeps only
`summary.md`, `sweep.csv` and the two reports; the per-run records, logs,
manifests and lock samples stay where the run wrote them.
