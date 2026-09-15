#!/bin/bash
# Tear down the TiDB probe cluster (PD + TiKV + TiDB) and its network.
docker rm -f crmarena-tidb crmarena-tidb-kv crmarena-tidb-pd 2>/dev/null || true
docker network rm crmarena-tidb-net 2>/dev/null || true
echo "TiDB cluster stopped and removed."
