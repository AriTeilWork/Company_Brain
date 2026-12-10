#!/usr/bin/env bash
set -euo pipefail

revision=${1:-}
if [[ ! "$revision" =~ ^[a-f0-9]{40}$ ]]; then
    echo 'Expected a full Git commit SHA' >&2
    exit 1
fi

repo=/opt/company-brain
python=$repo/.venv/bin/python
env_file=/etc/company-brain/backend.env
service_user=companybrain
service=company-brain-backend

if [[ ! -x "$python" || ! -r "$env_file" ]]; then
    echo 'Set up the backend virtual environment and systemd environment file first' >&2
    exit 1
fi

exec 9>/run/lock/company-brain-backend-deploy.lock
if ! flock --nonblock 9; then
    echo 'A backend deployment is already running' >&2
    exit 1
fi

service_git() {
    runuser -u "$service_user" -- git -C "$repo" "$@"
}

branch=$(service_git branch --show-current)
tracked_changes=$(service_git status --porcelain --untracked-files=no)
if [[ "$branch" != main || -n "$tracked_changes" ]]; then
    echo 'The server checkout must be on main with no tracked local changes' >&2
    exit 1
fi

export GIT_TERMINAL_PROMPT=0
service_git fetch --no-tags origin refs/heads/main
if ! service_git merge-base --is-ancestor "$revision" FETCH_HEAD ||
   ! service_git merge-base --is-ancestor HEAD "$revision"; then
    echo 'The checked commit must be on remote main and fast-forward the server checkout' >&2
    exit 1
fi

printf 'Updating backend from %s to %s\n' "$(service_git rev-parse HEAD)" "$revision"
service_git merge --ff-only "$revision"
runuser -u "$service_user" -- "$python" -m pip install --no-input -r "$repo/backend/requirements.txt"

# Run Alembic with the same service account and environment file as FastAPI.
systemd-run --quiet --wait --collect --pipe \
    --property=Type=exec --property="User=$service_user" --property="Group=$service_user" \
    --property="EnvironmentFile=$env_file" --working-directory="$repo/backend" \
    "$python" -m alembic upgrade head </dev/null

systemctl restart "$service"
curl --fail --silent --show-error --retry 8 --retry-connrefused --retry-delay 2 --max-time 5 \
    http://10.0.3.122/api/v1/health |
    grep -E '"status"[[:space:]]*:[[:space:]]*"healthy"' > /dev/null
systemctl is-active --quiet "$service"
printf 'Backend %s is healthy through the gateway\n' "$revision"
