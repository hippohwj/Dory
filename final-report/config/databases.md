# Databases

What each run found on its server (versions, limits, settings) is in its set's `config.json` and
`<set>.environment.json` under `data/`. This page is how the servers were made. Every server listens on the
machine that also runs the client; ports, names and passwords are your own.

## Images and limits

| Server | Image | CPUs | Memory | Settings |
| --- | --- | --- | --- | --- |
| PostgreSQL 16.11, task 8 | `postgres@sha256:6e9bbed548cc1ca776dd4685cfea9efe60d58df91186ec6bad7328fd03b388a5` | 8 | 4 GB | the image's defaults (shared_buffers 128 MB); `max_connections` 200; 600 in E1's runs of 2026-12-21; 1200 in E1's with a 300 s deadline, in E7's and in E8's of the requests alone up to their limit; 2000 in E8's at seven points a line (`e8-seven-*`) |
| PostgreSQL 16.11, TPC-C | the same | not limited (8) | 16 GB | the image's defaults; `max_connections` 600 |
| SQL Server 2022 (16.0.4325.4), task 8 | `mcr.microsoft.com/mssql/server@sha256:4525e3efac9f3e241cb003bb2ff2a82818b502f37e12049d788b1a9fa7e13b7f` | 8 | 16 GB | Developer edition; `MSSQL_MEMORY_LIMIT_MB` 12288; recovery model SIMPLE (set on `model`) |
| SQL Server 2022, TPC-C | the same | not limited (8) | 16 GB | the same |

```bash
docker run -d --name task8-postgres --network host --cpus 8 --memory 4g \
  -e POSTGRES_USER=dory -e POSTGRES_PASSWORD -v task8-postgres:/var/lib/postgresql/data \
  postgres@sha256:6e9bbed548cc1ca776dd4685cfea9efe60d58df91186ec6bad7328fd03b388a5 \
  -c listen_addresses=127.0.0.1 -c port=55432 -c max_connections=600

docker run -d --name tpcc-postgres --network host --memory 16g \
  -e POSTGRES_USER=dory -e POSTGRES_PASSWORD -v tpcc-postgres:/var/lib/postgresql/data \
  postgres@sha256:6e9bbed548cc1ca776dd4685cfea9efe60d58df91186ec6bad7328fd03b388a5 \
  -c listen_addresses=127.0.0.1 -c port=55433 -c max_connections=600

# Task 8's; TPC-C's without --cpus, on a port of its own (51434).
docker run -d --name task8-mssql --network host --cpus 8 --memory 16g \
  -e ACCEPT_EULA=Y -e MSSQL_PID=Developer -e MSSQL_SA_PASSWORD -e MSSQL_MEMORY_LIMIT_MB=12288 \
  -e MSSQL_IP_ADDRESS=127.0.0.1 -e MSSQL_TCP_PORT=51433 -v task8-mssql:/var/opt/mssql \
  mcr.microsoft.com/mssql/server@sha256:4525e3efac9f3e241cb003bb2ff2a82818b502f37e12049d788b1a9fa7e13b7f
```

To change `max_connections` afterwards: `ALTER SYSTEM SET max_connections = 2000` and a restart of the container if it
was made without `-c max_connections`; else make the container again with the other number (its data is in the volume).

The PostgreSQL role is a superuser; the SQL Server login is a sysadmin (it creates, backs up and restores
databases). On SQL Server, once: `ALTER DATABASE model SET RECOVERY SIMPLE`.

Microsoft's registry no longer serves the SQL Server image the runs used under that digest (checked 2026-12-31).
`mcr.microsoft.com/mssql/server:2022-CU28-GDR1-ubuntu-22.04` is the closest one it has; no run was made on it.

## What the run scripts set themselves

The scripts make each run's database again from a template before every run, and set on that database only:

| Runs | Setting |
| --- | --- |
| Every method and the OLTP load, every business transaction (except TPC-C's Plain on PostgreSQL, whose tools run at the default READ COMMITTED) | SERIALIZABLE. Long-2PL: lock-based, task 8's seat rows read under update locks. Long-OCC and Long-OCC + Cache: memory-optimized tables read `WITH (SERIALIZABLE)` through views |
| E1, E5, E6 | full durability |
| E3, E7, E8, E10 | commits do not wait for the log's flush: `synchronous_commit = off`, `DELAYED_DURABILITY = FORCED` |
| E3, E10 on PostgreSQL | `enable_seqscan = off`, `jit = off`, for every method |

## Templates, once a server

With the variables of `environment.example.sh`:

```bash
cd tau-bench && python -m premise_bench.task8_common build-template                       # and with each of 2pl's and occ's variables
cd agent-tpcc && CROSS_WAREHOUSES=1 python openai_agents/cross.py template --database SET  # SET: pg, 2pl, occ; for E3 (c)(d) also with CROSS_WAREHOUSES=8
```

The OLTP load of E10 is go-tpc with the patches of `agent-tpcc/openai_agents/go-tpc-open/`
(`sh build.sh` there builds it).
