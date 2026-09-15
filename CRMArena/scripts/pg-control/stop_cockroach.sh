#!/bin/bash
# Stop and remove the CockroachDB container.
# Data is not persisted (no -v volume mount), so this discards all
# migrated data. Re-run start_cockroach.sh + migration to recreate.
set -e

if ! docker ps -a --format '{{.Names}}' | grep -q '^crmarena-cr$'; then
    echo "Container crmarena-cr not found (already stopped/removed)."
    exit 0
fi

docker stop crmarena-cr >/dev/null
docker rm crmarena-cr >/dev/null
echo "Stopped and removed crmarena-cr."
