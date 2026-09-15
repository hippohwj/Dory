#!/bin/bash
# Stand up a minimal real TiDB cluster (PD + TiKV + TiDB) as three docker
# containers on a shared network, for the Phase 5d true-OCC baseline probe.
# Mirrors the docker-run pattern of start_cockroach.sh / start_doltgres.sh.
#
# Real TiKV (not the embedded unistore engine) is used on purpose: the probe
# measures concurrency/lock behavior, which unistore may not reproduce
# faithfully.
#
# TiDB listens on host port 4000 (MySQL wire protocol), user root, no password.
# Requires pymysql in the venv for the readiness check.
set -e

TIDB_VERSION="${TIDB_VERSION:-latest}"
NET=crmarena-tidb-net
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

# Idempotent: clear any prior containers with these names
docker rm -f crmarena-tidb crmarena-tidb-kv crmarena-tidb-pd 2>/dev/null || true
docker network create "$NET" 2>/dev/null || true

# PD - placement driver: metadata + timestamp oracle
docker run -d --name crmarena-tidb-pd --network "$NET" \
  pingcap/pd:"$TIDB_VERSION" \
  --name=pd --data-dir=/data \
  --client-urls=http://0.0.0.0:2379 --advertise-client-urls=http://crmarena-tidb-pd:2379 \
  --peer-urls=http://0.0.0.0:2380   --advertise-peer-urls=http://crmarena-tidb-pd:2380

# TiKV - distributed transactional KV storage.
# Mount tikv-probe.toml to disable the 5GiB reserve-space check (host is
# disk-constrained; default would reject writes with disk_full).
docker run -d --name crmarena-tidb-kv --network "$NET" \
  -v "$REPO_ROOT/scripts/pg-control/tikv-probe.toml:/tikv.toml:ro" \
  pingcap/tikv:"$TIDB_VERSION" \
  --pd=crmarena-tidb-pd:2379 --data-dir=/data \
  --addr=0.0.0.0:20160 --advertise-addr=crmarena-tidb-kv:20160 \
  --config=/tikv.toml

# TiDB - stateless SQL layer; MySQL protocol on 4000
docker run -d --name crmarena-tidb --network "$NET" -p 4000:4000 \
  pingcap/tidb:"$TIDB_VERSION" \
  --store=tikv --path=crmarena-tidb-pd:2379 --advertise-address=crmarena-tidb

echo "containers started; waiting for TiDB to accept queries on :4000 ..."
for i in $(seq 1 120); do
  if "$REPO_ROOT/.venv/bin/python3" -c "import pymysql; pymysql.connect(host='127.0.0.1',port=4000,user='root',password='').cursor().execute('SELECT 1')" 2>/dev/null; then
    echo "TiDB ready after ${i}s (version=$TIDB_VERSION)"
    exit 0
  fi
  sleep 1
done
echo "TIMEOUT: TiDB not ready within 120s. Check: docker logs crmarena-tidb ; docker logs crmarena-tidb-kv"
exit 1
