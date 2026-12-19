#!/bin/bash
# The machine a Section 7 set ran on, written once beside the set's directory:
# the VM's type (VM_TYPE, as the cloud names it), its processors and memory,
# and the processor and memory limits of the database's Docker container (0:
# none). No host name, address or container name is written.
#
# usage: results/eval-environment.sh FILE [CONTAINER]
FILE=${1:?usage: $0 FILE [CONTAINER]}
CONTAINER=${2:-}
[ -e "$FILE" ] && exit 0
LIMITS=null
if [ -n "$CONTAINER" ]; then
  LIMITS=$(docker inspect -f '{"nano_cpus": {{.HostConfig.NanoCpus}}, "memory_bytes": {{.HostConfig.Memory}}}' \
    "$CONTAINER" 2> /dev/null) || LIMITS=null
fi
mkdir -p "$(dirname "$FILE")"
cat > "$FILE" <<JSON
{"vm_type": "${VM_TYPE:-}", "processors": $(nproc), "memory_kb": $(awk '/^MemTotal/ {print $2}' /proc/meminfo),
 "database_container_limits": $LIMITS, "recorded": "$(date -u +%FT%TZ)"}
JSON
