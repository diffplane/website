#!/bin/sh
# The recording stack (stack.yml): ./stack.sh up | down | <any docker compose command>
# DIFFPLANE_REPO: the Diffplane checkout to build and run (default: ../../../diffplane_security).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "${DIFFPLANE_REPO:-$here/../../../diffplane_security}" && pwd)
export RECORD_DIR="$here"
dc() { docker compose -p diffplane-rec --project-directory "$repo" -f "$repo/docker-compose.yml" -f "$here/stack.yml" "$@"; }
case "${1:-}" in
  up)
    [ -f "$repo/examples/gitlab-ci-datacenters/demo/keys/dc1/id_ed25519" ] ||
        "$repo/examples/gitlab-ci-datacenters/make-dc-keys.sh" "$repo/examples/gitlab-ci-datacenters/demo/keys"
    # A throwaway Receptor mesh CA (gitignored), so Diffplane can issue node bundles.
    # Readable by the app's unprivileged user: acceptable for a demo CA only.
    if [ ! -f "$here/.pki/ca.key" ]; then
        RECEPTOR_IMAGE=${RECEPTOR_IMAGE:-diffplane-rec-receptor-dc:latest} \
            "$repo/scripts/receptor-pki.sh" "$here/.pki" --controller-dns receptor-node-01
    fi
    chmod -R a+rX "$here/.pki"
    mkdir -p "$here/.opa-data"
    dc up -d --build --wait ;;
  down) dc down -v ;;
  *) dc "$@" ;;
esac
