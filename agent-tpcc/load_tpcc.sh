#!/bin/bash
set -euo pipefail

SRC="postgresql://junhaohu@127.0.0.1:5432/tpcc"
DST="postgresql://postgres:password@127.0.0.1:5433/tpcc_import"

BATCH=10000

# 按 TPC-C 表顺序导入
TABLES=(
  warehouse
  district
  item
  customer
  history
  orders
  new_order
  order_line
  stock
)

for table in "${TABLES[@]}"; do
    echo "===== Loading $table ====="

    total=$(psql "$SRC" -Atc "SELECT COUNT(*) FROM $table")
    offset=0

    while [ "$offset" -lt "$total" ]; do
        echo "  $table: $offset / $total"

        # PostgreSQL 导出当前批次
        psql "$SRC" -q -c \
          "\copy (SELECT * FROM $table LIMIT $BATCH OFFSET $offset) TO '/tmp/tpcc_batch.csv' WITH (FORMAT csv)"

        # Doltgres 导入当前批次
        psql "$DST" -q -c \
          "\copy $table FROM '/tmp/tpcc_batch.csv' WITH (FORMAT csv)"

        offset=$((offset + BATCH))
    done

    echo "===== Finished $table ====="
done

rm -f /tmp/tpcc_batch.csv
echo "All tables loaded!"
