#!/usr/bin/env bash
set -Eeuo pipefail

test_root=$(mktemp -d "${RUNNER_TEMP:-/tmp}/ccr-machines.XXXXXXXX")
mkdir -p "$test_root/socket" "$test_root/data/terminals"
engine=${ENGINE:-podman}
name="ccr-ci-$RANDOM-$$"
label="ccr-chat.open-terminal.managed=$name"
network="$name-control"
export MACHINES_API_KEY
MACHINES_API_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')

cleanup() {
  local exit_code=$?
  if ((exit_code != 0)); then
    "$engine" ps -a --filter "label=$label" --format '{{.Names}} {{.Status}}' || true
    for container in "$name" "$name-api"; do
      "$engine" logs --tail 20 "$container" 2>&1 | sed "s/$MACHINES_API_KEY/[redacted]/g" || true
    done
  fi
  "$engine" rm -f "$name" "$name-api" >/dev/null 2>&1 || true
  "$engine" ps -aq --filter "label=$label" | xargs -r "$engine" rm -f >/dev/null || true
  "$engine" network ls -q --filter "label=$label" | xargs -r "$engine" network rm >/dev/null || true
  "$engine" network rm "$network" >/dev/null || true
  rm -rf "$test_root"
}

trap 'printf "Rootless lifecycle check failed at line %s\n" "$LINENO" >&2' ERR
if [[ $engine == podman ]]; then
  test "$(podman info --format '{{.Host.Security.Rootless}}')" = true
  test "$(podman info --format '{{.Host.CgroupsVersion}}')" = v2
  systemctl --user start podman.socket
  engine_socket="$XDG_RUNTIME_DIR/podman/podman.sock"
  userns=(--userns keep-id:uid=1000,gid=1000)
  api_options=(-e MACHINES_ENGINE=podman --security-opt label=disable)
  worker_image=localhost/ccr-build-terminal:latest
  api_image=localhost/ccr-build-machines-api:latest
else
  test "$engine" = docker
  engine_socket=/var/run/docker.sock
  userns=()
  api_options=(--group-add "$(stat -c %g "$engine_socket")")
  worker_image=local/ccr-open-terminal:dev
  api_image=local/ccr-machines-api:review
fi
trap cleanup EXIT
test -S "$engine_socket"
"$engine" network create --internal "$network"

"$engine" run -d --name "$name-api" --network none \
  "${userns[@]}" --user 1000:1000 --read-only \
  --cap-drop ALL --security-opt no-new-privileges "${api_options[@]}" \
  -e "MACHINES_MANAGER_NAME=$name" -e MACHINES_ENGINE_SOCKET=/run/engine/podman.sock \
  -e "MACHINES_WORKER_IMAGE=$worker_image" \
  -e "MACHINES_HOST_DATA_DIR=$test_root/data/terminals" \
  -v "$engine_socket:/run/engine/podman.sock:ro" \
  -v "$test_root/socket:/proxy" -v "$test_root/data/terminals:/workspace-data" \
  "$api_image"

for attempt in {1..30}; do
  if curl --silent --fail --unix-socket "$test_root/socket/docker.sock" http://localhost/_ping >/dev/null; then break; fi
  sleep 1
done
curl --silent --fail --unix-socket "$test_root/socket/docker.sock" http://localhost/_ping >/dev/null
test "$(curl --silent --output /dev/null --write-out '%{http_code}' \
  --unix-socket "$test_root/socket/docker.sock" "http://localhost/containers/$name-api/json")" = 403

"$engine" run -d --name "$name" --label ccr-chat.open-terminal.manager=true --network "$network" \
  "${userns[@]}" --user 1000:1000 --read-only \
  --cap-drop ALL --security-opt no-new-privileges \
  -e MACHINES_API_KEY -e DOCKER_HOST=unix:///proxy/docker.sock \
  -e MACHINES_ENABLE_UI=false -e MACHINES_IMAGE_PULL_POLICY=Never \
  -e "MACHINES_IMAGE=$worker_image" -e "MACHINES_DOCKER_NETWORK=net-{workload}" \
  -e MACHINES_DOCKER_CONTAINER_NAME_PREFIX=ccr-machine -e MACHINES_DOCKER_DATA_DIR=/app/data/terminals \
  -e "MACHINES_DOCKER_HOST_DATA_DIR=$test_root/data/terminals" \
  -v "$test_root/data:/app/data:z" -v "$test_root/socket:/proxy:ro,z" \
  localhost/ccr-machines:9ec1d35
"$engine" exec -i "$name" python - <<'PY'
from http.client import HTTPException
import httpx
import json
import os
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

base = "http://127.0.0.1:3000"
key = os.environ["MACHINES_API_KEY"]
templates = "/api/v1/machines/templates"
template = "rootless-ci-" + os.urandom(6).hex()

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
    print("The first worker is ready on the workspace network.", flush=True)
    execute("user-a", 'set -eu; test "$(id -u)" = 1000; test ! -S /var/run/docker.sock; '
                      'test ! -S /run/engine/podman.sock; '
                      'test "$(cat /sys/fs/cgroup/memory.max)" = 2684354560; '
                      'printf preserved > /home/user/workspace-test')
    execute("user-b", "test ! -e /home/user/workspace-test")
    for user in ("user-a", "user-b"):
        execute(user, "test -r /proc/net/route && ! grep -Eq '^[^[:space:]]+[[:space:]]+00000000[[:space:]]' /proc/net/route")
    with httpx.Client(transport=httpx.HTTPTransport(uds="/proxy/docker.sock"), base_url="http://localhost") as engine:
        assert engine.post("/networks/create", json={}).status_code == 403
        workers = engine.get("/containers/json").raise_for_status().json()
        assert len(workers) == 2
        bridges = set()
        for worker in workers:
            info = engine.get(f"/containers/{worker['Id']}/json").raise_for_status().json()
            network = "net-" + info["Name"].lstrip("/")
            assert set(info["NetworkSettings"]["Networks"]) == {network}
            bridges.add(network)
        assert len(bridges) == 2
    print("Workers use separate bridges and have no default route.", flush=True)
    for _ in range(30):
        items = call(f"{templates}/{template}/instances")
        if len(items) == 2 and all(item["status"] == "stopped" for item in items):
            break
        time.sleep(5)
    else:
        raise RuntimeError("Idle cleanup did not remove the two workspaces")
    execute("user-a", 'test "$(cat /home/user/workspace-test)" = preserved')
    print("Verified lifecycle: separate users, memory, no API socket in workers, idle removal and file persistence.")
finally:
    call(f"{templates}/{template}", "DELETE")
PY
