#!/usr/bin/env bash
# Ship the code to the VM and (re)start the demo there. Run on your own machine:
#   deploy/deploy.sh          upload, rebuild, wait until healthy
#   deploy/deploy.sh --list   only list the files that would be uploaded
# Needs `ssh $DEPLOY_HOST` to work and ~/$DEPLOY_DIR/.env on the VM (deploy/README.md).
set -euo pipefail

host="${DEPLOY_HOST:-vps-tw}"
dir="${DEPLOY_DIR:-evidence-demo}"     # relative to the remote home directory
docker="${DEPLOY_DOCKER:-docker}"      # "sudo docker" if the remote user is not in the docker group
root="$(cd "$(dirname "$0")/.." && pwd)"

# Code only: no secrets, no local data, no dev-only folders, no macOS metadata.
pack() {
    COPYFILE_DISABLE=1 tar -C "$root" -czf - --no-xattrs --no-mac-metadata --exclude ./.git --exclude ./.claude \
        --exclude ./.env --exclude ./.venv --exclude ./.pytest_cache --exclude '__pycache__' \
        --exclude ./build --exclude ./runtime --exclude ./design --exclude ./tests --exclude ./eval .
}

if [[ "${1:-}" == "--list" ]]; then
    pack | tar -tzf - | sort
    exit 0
fi

# Unpack next to the live copy, carry its .env over, then swap; the previous copy stays as $dir.old.
pack | ssh "$host" "set -e
    test -f '$dir/.env' || { echo 'missing ~/$dir/.env on the VM; see deploy/README.md' >&2; cat >/dev/null; exit 1; }
    rm -rf '$dir.new' && mkdir '$dir.new' && tar -xzf - -C '$dir.new'
    cp -p '$dir/.env' '$dir.new/.env'
    rm -rf '$dir.old' && mv '$dir' '$dir.old' && mv '$dir.new' '$dir'"

ssh "$host" "set -e; cd '$dir'
    $docker compose --env-file .env -f deploy/compose.yaml up -d --build --wait --wait-timeout 300
    $docker compose --env-file .env -f deploy/compose.yaml ps
    bind=\$(sed -n 's/^DEMO_BIND=//p' .env); port=\$(sed -n 's/^DEMO_PORT=//p' .env)
    curl -fsS \"http://\${bind:-127.0.0.1}:\${port:-8765}/api/health\"; echo"
