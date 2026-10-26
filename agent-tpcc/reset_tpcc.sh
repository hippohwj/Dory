dropdb -h 127.0.0.1 -U junhaohu tpcc
createdb -h 127.0.0.1 -U junhaohu tpcc

go-tpc tpcc prepare \
  -d postgres \
  -H 127.0.0.1 \
  -P 5432 \
  -U junhaohu \
  -D tpcc \
  --conn-params sslmode=disable \
  --warehouses 20
