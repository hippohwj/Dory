
export PATH="$HOME/.go-tpc/bin:$PATH"

mkdir -p logs/tpcc_only

# 如果当前 session 已设置 PGPASSWORD，这两行可以跳过
export PGPASSWORD

for repeat in 1 2 3; do
    echo "========== TPC-C ONLY: REPEAT $repeat =========="

    go-tpc tpcc run \
        -d postgres \
        -H 127.0.0.1 \
        -P 5432 \
        -U junhaohu \
        -p "$PGPASSWORD" \
        -D tpcc \
        --conn-params sslmode=disable \
        --warehouses 20 \
        -T 8 \
        --time 60s \
        > "logs/tpcc_only/repeat_${repeat}.log" 2>&1

    grep '\[Summary\] NEW_ORDER' \
        "logs/tpcc_only/repeat_${repeat}.log"
done
