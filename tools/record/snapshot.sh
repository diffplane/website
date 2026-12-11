#!/bin/sh
# Save or restore the recording stack's data, so every clip (and every retake) starts
# from the same seeded state.
#
#   ./snapshot.sh save       after seeding: .snapshot/{diffplane,facts}.dump
#   ./snapshot.sh restore    before recording a clip that changes data
#
# Restore also empties the external audit anchor file: its checkpoints would point at
# records that are not in the restored database.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
dc() { "$here/stack.sh" "$@"; }
mkdir -p "$here/.snapshot"
case "${1:-}" in
  save)
    dc exec -T db pg_dump -U diffplane -Fc diffplane > "$here/.snapshot/diffplane.dump"
    dc exec -T facts-db pg_dump -U facts -Fc facts > "$here/.snapshot/facts.dump"
    ls -la "$here/.snapshot" ;;
  restore)
    dc stop app >/dev/null
    dc exec -T db psql -U diffplane -d postgres -qc "DROP DATABASE diffplane WITH (FORCE)" -c "CREATE DATABASE diffplane"
    dc exec -T db pg_restore -U diffplane -d diffplane --no-owner --role=diffplane < "$here/.snapshot/diffplane.dump"
    dc exec -T facts-db psql -U facts -d postgres -qc "DROP DATABASE facts WITH (FORCE)" -c "CREATE DATABASE facts"
    dc exec -T facts-db pg_restore -U facts -d facts --no-owner --role=facts < "$here/.snapshot/facts.dump"
    dc start app >/dev/null
    dc exec -T app sh -c ': > /anchors/audit-anchors.jsonl' 2>/dev/null || true
    for i in $(seq 1 60); do
        [ "$(curl -s -o /dev/null -w '%{http_code}' localhost:8090/api/health/ready)" = 200 ] && break; sleep 2
    done
    echo restored ;;
  *) echo "usage: $0 save|restore" >&2; exit 2 ;;
esac
