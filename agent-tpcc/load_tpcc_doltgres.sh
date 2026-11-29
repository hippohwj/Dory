cat > load_tpcc_doltgres.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

# ========== CONFIG ==========

# PostgreSQL source
SRC_HOST="${SRC_HOST:-127.0.0.1}"
SRC_PORT="${SRC_PORT:-5432}"
SRC_USER="${SRC_USER:-junhaohu}"
SRC_DB="${SRC_DB:-tpcc}"

# Doltgres destination
DST_HOST="${DST_HOST:-127.0.0.1}"
DST_PORT="${DST_PORT:-5433}"
DST_USER="${DST_USER:-postgres}"
DST_PASSWORD="${DST_PASSWORD:-password}"
DST_DB="${DST_DB:-tpcc_load}"

# Number of warehouses
WAREHOUSES="${WAREHOUSES:-20}"

# Disk safety limits (GiB)
DOLT_DATA_DIR="${DOLT_DATA_DIR:-$HOME/doltgres/databases}"
MAX_DISK_GB="${MAX_DISK_GB:-60}"
MIN_FREE_GB="${MIN_FREE_GB:-30}"
CHECK_EVERY="${CHECK_EVERY:-5}"

# ========== STATE ==========

STATE_DIR="./tpcc_import_state_${DST_DB}"
mkdir -p "$STATE_DIR"

DONE="$STATE_DIR/completed.txt"
touch "$DONE"

src() {
  psql -X -v ON_ERROR_STOP=1 \
    -h "$SRC_HOST" -p "$SRC_PORT" \
    -U "$SRC_USER" -d "$SRC_DB" "$@"
}

dst() {
  PGPASSWORD="$DST_PASSWORD" psql \
    -X -v ON_ERROR_STOP=1 \
    -h "$DST_HOST" -p "$DST_PORT" \
    -U "$DST_USER" -d "$DST_DB" "$@"
}

admin() {
  PGPASSWORD="$DST_PASSWORD" psql \
    -X -v ON_ERROR_STOP=1 \
    -h "$DST_HOST" -p "$DST_PORT" \
    -U "$DST_USER" -d postgres "$@"
}

# ========== DISK CHECK ==========

check_disk() {
  local used_kb free_kb

  used_kb=$(du -sk "$DOLT_DATA_DIR" | awk '{print $1}')
  free_kb=$(df -Pk "$DOLT_DATA_DIR" | awk 'END {print $4}')

  echo "[DISK] Used: $((used_kb / 1048576)) GiB / ${MAX_DISK_GB} GiB"
  echo "[DISK] Free: $((free_kb / 1048576)) GiB"

  if (( used_kb >= MAX_DISK_GB * 1048576 )); then
    echo "ERROR: Doltgres disk limit reached!"
    exit 1
  fi

  if (( free_kb <= MIN_FREE_GB * 1048576 )); then
    echo "ERROR: Not enough free disk space!"
    exit 1
  fi
}

if [[ ! -d "$DOLT_DATA_DIR" ]]; then
  echo "ERROR: Doltgres data directory not found: $DOLT_DATA_DIR"
  exit 1
fi

check_disk

# ========== INITIALIZE DATABASE ==========

TABLES=(
  item
  warehouse
  district
  stock
  customer
  orders
  new_order
  order_line
  history
)

if [[ ! -f "$STATE_DIR/initialized" ]]; then

  echo "===== Creating Doltgres database ====="

  # Fails if database already exists. Does not overwrite it.
  admin -c "CREATE DATABASE \"$DST_DB\";"

  echo "===== Exporting PostgreSQL schema ====="

  selected=()
  for table in "${TABLES[@]}"; do
    selected+=(-t "public.$table")
  done

  pg_dump \
    -h "$SRC_HOST" \
    -p "$SRC_PORT" \
    -U "$SRC_USER" \
    -d "$SRC_DB" \
    --section=pre-data \
    --no-owner \
    --no-privileges \
    "${selected[@]}" \
    -f "$STATE_DIR/schema.sql"

  echo "===== Creating tables ====="

  dst -q -f "$STATE_DIR/schema.sql"

  echo "===== Creating primary keys FIRST ====="

  src -Atq -c "
    SELECT format(
      'ALTER TABLE %I.%I ADD CONSTRAINT %I %s;',
      n.nspname,
      t.relname,
      c.conname,
      pg_get_constraintdef(c.oid)
    )
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE c.contype = 'p'
      AND n.nspname = 'public'
      AND t.relname IN (
        'item','warehouse','district','stock',
        'customer','orders','new_order',
        'order_line','history'
      )
    ORDER BY t.relname;
  " > "$STATE_DIR/primary_keys.sql"

  dst -q -f "$STATE_DIR/primary_keys.sql"

  touch "$STATE_DIR/initialized"
fi

# ========== BATCH COPY ==========

batch_count=0

copy_batch() {
  local table="$1"
  local filter="$2"
  local ordering="$3"
  local key="$4"

  # Skip completed batches
  if grep -qxF "$key" "$DONE"; then
    return
  fi

  echo "[COPY] $key"

  # PostgreSQL -> pipe -> Doltgres
  # No intermediate CSV file.
  src -q -c "\copy (
    SELECT *
    FROM public.$table
    WHERE $filter
    ORDER BY $ordering
  ) TO STDOUT WITH (FORMAT csv)" \
    | dst -q -c "\copy public.$table FROM STDIN WITH (FORMAT csv)"

  # Mark batch completed only after successful COPY
  echo "$key" >> "$DONE"

  batch_count=$((batch_count + 1))

  if (( batch_count % CHECK_EVERY == 0 )); then
    check_disk
  fi
}

# ========== GLOBAL TABLES ==========

echo "===== Loading warehouse ====="

copy_batch \
  warehouse \
  "w_id BETWEEN 1 AND $WAREHOUSES" \
  "w_id" \
  "warehouse"

echo "===== Loading item ====="

for ((lo=1; lo<=100000; lo+=10000)); do
  hi=$((lo + 9999))

  copy_batch \
    item \
    "i_id BETWEEN $lo AND $hi" \
    "i_id" \
    "item:$lo"
done

# ========== PER WAREHOUSE ==========

for ((w=1; w<=WAREHOUSES; w++)); do

  echo ""
  echo "========================================"
  echo "WAREHOUSE $w / $WAREHOUSES"
  echo "========================================"

  # District
  copy_batch \
    district \
    "d_w_id=$w" \
    "d_w_id,d_id" \
    "district:$w"

  # Stock: 10,000 rows per batch
  for ((lo=1; lo<=100000; lo+=10000)); do
    hi=$((lo + 9999))

    copy_batch \
      stock \
      "s_w_id=$w AND s_i_id BETWEEN $lo AND $hi" \
      "s_w_id,s_i_id" \
      "stock:$w:$lo"
  done

  # 10 districts per warehouse
  for ((d=1; d<=10; d++)); do

    echo "---- District $d ----"

    # Customer: ~3,000 rows
    copy_batch \
      customer \
      "c_w_id=$w AND c_d_id=$d" \
      "c_w_id,c_d_id,c_id" \
      "customer:$w:$d"

    # Orders: ~3,000 rows
    copy_batch \
      orders \
      "o_w_id=$w AND o_d_id=$d" \
      "o_w_id,o_d_id,o_id" \
      "orders:$w:$d"

    # New orders
    copy_batch \
      new_order \
      "no_w_id=$w AND no_d_id=$d" \
      "no_w_id,no_d_id,no_o_id" \
      "new_order:$w:$d"

    # Order lines: 1,000 order IDs per batch
    max_o=$(src -Atqc "
      SELECT COALESCE(MAX(ol_o_id),0)
      FROM public.order_line
      WHERE ol_w_id=$w AND ol_d_id=$d
    ")

    for ((lo=1; lo<=max_o; lo+=1000)); do
      hi=$((lo + 999))

      copy_batch \
        order_line \
        "ol_w_id=$w AND ol_d_id=$d AND ol_o_id BETWEEN $lo AND $hi" \
        "ol_w_id,ol_d_id,ol_o_id,ol_number" \
        "order_line:$w:$d:$lo"
    done

    # History: ~3,000 rows per district
    copy_batch \
      history \
      "h_w_id=$w AND h_d_id=$d" \
      "h_date,h_c_id" \
      "history:$w:$d"

  done

  check_disk
done

# ========== VERIFY COUNTS ==========

echo ""
echo "===== Verifying row counts ====="

for table in "${TABLES[@]}"; do

  case "$table" in
    item)
      filter="TRUE"
      ;;
    warehouse)
      filter="w_id BETWEEN 1 AND $WAREHOUSES"
      ;;
    district)
      filter="d_w_id BETWEEN 1 AND $WAREHOUSES"
      ;;
    stock)
      filter="s_w_id BETWEEN 1 AND $WAREHOUSES"
      ;;
    customer)
      filter="c_w_id BETWEEN 1 AND $WAREHOUSES"
      ;;
    orders)
      filter="o_w_id BETWEEN 1 AND $WAREHOUSES"
      ;;
    new_order)
      filter="no_w_id BETWEEN 1 AND $WAREHOUSES"
      ;;
    order_line)
      filter="ol_w_id BETWEEN 1 AND $WAREHOUSES"
      ;;
    history)
      filter="h_w_id BETWEEN 1 AND $WAREHOUSES"
      ;;
  esac

  source_count=$(src -Atqc "
    SELECT COUNT(*)
    FROM public.$table
    WHERE $filter
  ")

  target_count=$(dst -Atqc "
    SELECT COUNT(*)
    FROM public.$table
  ")

  echo "$table: PostgreSQL=$source_count Doltgres=$target_count"

  if [[ "$source_count" != "$target_count" ]]; then
    echo "ERROR: Row count mismatch for $table"
    exit 1
  fi
done

# ========== COMMIT ==========

check_disk

if [[ ! -f "$STATE_DIR/committed" ]]; then
  echo "===== Creating initial Dolt commit ====="

  dst -c "SELECT dolt_commit('-Am', 'Initial TPC-C dataset');"

  touch "$STATE_DIR/committed"
fi

echo ""
echo "========================================"
echo "SUCCESS: TPC-C data imported!"
echo "Destination: $DST_DB"
echo "========================================"
echo "NOTE: Secondary indexes and foreign keys were not imported."
EOF
