#!/bin/sh
# Builds go-tpc-open: pingcap/go-tpc at COMMIT with open-loop.patch,
# sqlserver.patch and txn-timeout.patch, their tests run first. Needs git and either Go 1.25 or
# Docker (the golang:1.25 image is used then). Built the way upstream's
# Makefile builds go-tpc (GOEXPERIMENT=jsonv2, no cgo), so the binary runs
# on any Linux of the same architecture.
#
# Usage: sh build.sh [OUT]    OUT: where the binary goes (./go-tpc-open)
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
OUT="${1:-go-tpc-open}"
case "$OUT" in /*) ;; *) OUT="$PWD/$OUT" ;; esac
COMMIT=24ca1715f9c15f6f8e5d383b7baa9600f58e2ec5
SHORT=$(printf '%s' "$COMMIT" | cut -c1-7)
FLAGS="-X main.version=open-$SHORT -X main.commit=$COMMIT"

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' 0
git clone -q https://github.com/pingcap/go-tpc.git "$WORK/go-tpc"
cd "$WORK/go-tpc"
git checkout -q "$COMMIT"
git apply "$HERE/open-loop.patch"
git apply "$HERE/sqlserver.patch"
git apply "$HERE/txn-timeout.patch"

if command -v go >/dev/null 2>&1; then
    GOEXPERIMENT=jsonv2 CGO_ENABLED=0 go test ./cmd/go-tpc/ ./tpcc/
    GOEXPERIMENT=jsonv2 CGO_ENABLED=0 go build -ldflags "$FLAGS" -o go-tpc-open ./cmd/go-tpc
else
    docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e GOEXPERIMENT=jsonv2 -e CGO_ENABLED=0 \
        -v "$PWD:/src" -w /src golang:1.25 \
        sh -c "go test ./cmd/go-tpc/ ./tpcc/ && go build -ldflags '$FLAGS' -o go-tpc-open ./cmd/go-tpc"
fi
cp go-tpc-open "$OUT"
echo "built $OUT"
