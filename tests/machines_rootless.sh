#!/usr/bin/env bash
set -Eeuo pipefail

test_root=$(mktemp -d "${RUNNER_TEMP:-/tmp}/ccr-machines.XXXXXXXX")
mkdir -p "$test_root/socket" "$test_root/data/terminals"
network=ccr-machines-workspaces

cleanup() {
  local exit_code=$?
  if ((exit_code != 0)); then
    podman ps -a --filter label=ccr-chat.open-terminal.managed=true --format '{{.Names}} {{.Status}}' || true
    for name in ccr-ci-machines ccr-ci-machines-api; do
      podman logs --tail 20 "$name" 2>&1 | sed "s/$MACHINES_API_KEY/[redacted]/g" || true
    done
    journalctl --user -u podman.service --no-pager -n 20 | sed "s/$MACHINES_API_KEY/[redacted]/g" || true
  fi
  podman rm --force --ignore ccr-ci-machines ccr-ci-machines-api >/dev/null || true
  podman ps -aq --filter label=ccr-chat.open-terminal.managed=true | xargs -r podman rm --force >/dev/null || true
  podman network rm "$network" >/dev/null || true
  rm -rf "$test_root"
}

trap 'printf "Rootless lifecycle check failed at line %s\n" "$LINENO" >&2' ERR
test "$(podman info --format '{{.Host.Security.Rootless}}')" = true
test "$(podman info --format '{{.Host.CgroupsVersion}}')" = v2
export MACHINES_API_KEY
MACHINES_API_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
systemctl --user start podman.socket
engine_socket="$XDG_RUNTIME_DIR/podman/podman.sock"
trap cleanup EXIT
test -S "$engine_socket"
podman network create "$network"

worker_image=localhost/ccr-build-terminal:latest
podman run -d --name ccr-ci-machines-api --network none \
  --userns keep-id:uid=1000,gid=1000 --user 1000:1000 --read-only \
  --cap-drop ALL --security-opt no-new-privileges --security-opt label=disable \
  -e MACHINES_ENGINE=podman -e MACHINES_ENGINE_SOCKET=/run/engine/podman.sock \
  -e "MACHINES_WORKER_IMAGE=$worker_image" \
  -e "MACHINES_HOST_DATA_DIR=$test_root/data/terminals" \
  -v "$engine_socket:/run/engine/podman.sock:ro" \
  -v "$test_root/socket:/proxy" -v "$test_root/data/terminals:/workspace-data" \
  localhost/ccr-build-machines-api:latest

for attempt in {1..30}; do
  if curl --silent --fail --unix-socket "$test_root/socket/docker.sock" http://localhost/_ping >/dev/null; then break; fi
  sleep 1
done
curl --silent --fail --unix-socket "$test_root/socket/docker.sock" http://localhost/_ping >/dev/null
test "$(curl --silent --output /dev/null --write-out '%{http_code}' \
  --unix-socket "$test_root/socket/docker.sock" http://localhost/containers/ccr-ci-machines-api/json)" = 403

podman run -d --name ccr-ci-machines --network "$network" \
  --userns keep-id:uid=1000,gid=1000 --user 1000:1000 --read-only \
  --cap-drop ALL --security-opt no-new-privileges \
  -e MACHINES_API_KEY -e DOCKER_HOST=unix:///proxy/docker.sock \
  -e MACHINES_ENABLE_UI=false -e MACHINES_IMAGE_PULL_POLICY=Never \
  -e "MACHINES_IMAGE=$worker_image" -e "MACHINES_DOCKER_NETWORK=$network" \
  -e MACHINES_DOCKER_CONTAINER_NAME_PREFIX=ccr-machine -e MACHINES_DOCKER_DATA_DIR=/app/data/terminals \
  -e "MACHINES_DOCKER_HOST_DATA_DIR=$test_root/data/terminals" \
  -v "$test_root/data:/app/data:z" -v "$test_root/socket:/proxy:z" \
  ghcr.io/open-webui/terminals:0.5.2
podman exec -i ccr-ci-machines python - <<'PY'
from http.client import HTTPException
import json
import os
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

base = "http://127.0.0.1:3000"
key = os.environ["MACHINES_API_KEY"]
templates = "/api/v1/machines/templates"
template = "rootless-ci"

def call(path, method="GET", data=None, user=None):
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    if user:
        headers.update({"X-User-Id": user, "X-Machine-Template-Id": template})
    req = Request(base + path, data=json.dumps(data).encode() if data is not None else None, headers=headers, method=method)
    with urlopen(req, timeout=150) as response:
        body = response.read()
        return json.loads(body) if body else None

def execute(user, command):
    result = call("/execute?wait=10", "POST", {"command": command}, user)
    assert result["exit_code"] == 0, result.get("output")

for attempt in range(40):
    try:
        if call("/health")["status"]:
            break
    except (URLError, HTTPException, ConnectionError, TimeoutError):
        pass
    time.sleep(1)
else:
    raise RuntimeError("Terminals did not become healthy")

call(templates, "POST", {"id": template, "data": {
    "scope": "user",
    "idle_timeout_minutes": 1,
    "retention_period_minutes": 43200,
    "memory_limit": "2560Mi",
}})
try:
    call(f"{templates}/{template}/start", "POST", {"user_id": "user-a"})
    print("The first rootless worker is ready on the workspace network.", flush=True)
    execute("user-a", 'set -eu; test "$(id -u)" = 1000; test ! -S /var/run/docker.sock; '
                      'test ! -S /run/engine/podman.sock; '
                      'test "$(cat /sys/fs/cgroup/memory.max)" = 2684354560; '
                      'printf preserved > /home/user/workspace-test')
    execute("user-b", "test ! -e /home/user/workspace-test")
    for _ in range(30):
        items = call(f"{templates}/{template}/instances")
        if len(items) == 2 and all(item["status"] == "stopped" for item in items):
            break
        time.sleep(5)
    else:
        raise RuntimeError("Idle cleanup did not remove the two workspaces")
    execute("user-a", 'test "$(cat /home/user/workspace-test)" = preserved')
    print("Verified rootless Podman: separate users, memory, no API socket in workers, idle removal and file persistence.")
finally:
    call(f"{templates}/{template}", "DELETE")
PY
