"""Expose the Docker operations needed by the local Open Terminal orchestrator."""

import asyncio
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

IMAGE = os.environ.get("MACHINES_WORKER_IMAGE", "local/ccr-open-terminal:dev")
IMAGE_REPOSITORY, _, IMAGE_TAG = IMAGE.rpartition(":")
ENGINE_SOCKET = os.environ.get("MACHINES_ENGINE_SOCKET", "/var/run/docker.sock")
ROOTLESS_PODMAN = os.environ.get("MACHINES_ENGINE") == "podman"
MANAGER = os.environ.get("MACHINES_MANAGER_NAME", "ccr-machines")
OFFLINE = os.environ.get("OPEN_TERMINAL_OFFLINE", "true").lower() != "false"
NETWORK_LOCK = asyncio.Lock()
PREFIX = "ccr-machine-"
LABEL = "ccr-chat.open-terminal.managed"
NAME = re.compile(r"ccr-machine-[a-f0-9]{32}")
CONTAINER = re.compile(r"/containers/([a-z0-9-]+)(/json|/start)?")
API_VERSION = re.compile(r"^/v[0-9]+\.[0-9]+(?=/)")
DATA = Path("/workspace-data/.terminals")
HOST_DATA = Path(os.environ["MACHINES_HOST_DATA_DIR"]) / ".terminals"
RAM_LIMIT = 2560 * 1024**2
CPU_LIMIT = 2_000_000_000
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app):
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    transport = httpx.AsyncHTTPTransport(uds=ENGINE_SOCKET)
    async with httpx.AsyncClient(transport=transport, base_url="http://docker", timeout=90) as docker:
        app.state.docker = docker
        yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def deny():
    return JSONResponse({"message": "Docker operation outside the Machines policy"}, status_code=403)


def limited(value, maximum):
    return min(value, maximum) if type(value) is int and value > 0 else maximum


async def ensure_network(docker, name, *, create=False):
    """Only the manager and one worker may share this stack-owned bridge."""
    network = "net-" + name
    async with NETWORK_LOCK:
        manager = await docker.get(f"/containers/{MANAGER}/json")
        if manager.status_code != 200:
            return False
        info = manager.json()
        if info["Config"].get("Labels", {}).get("ccr-chat.open-terminal.manager") != "true":
            return False
        result = await docker.get(f"/networks/{network}")
        if result.status_code == 404 and create:
            result = await docker.post("/networks/create", json={
                "Name": network, "Driver": "bridge", "Internal": OFFLINE,
                "Labels": {LABEL: MANAGER},
            })
            if not result.is_success:
                return False
            result = await docker.get(f"/networks/{network}")
        if not result.is_success:
            return False
        bridge = result.json()
        if (bridge.get("Name") != network or (bridge.get("Labels") or {}).get(LABEL) != MANAGER
                or bridge.get("Internal") != OFFLINE):
            return False
        if network in (info.get("NetworkSettings", {}).get("Networks") or {}):
            return True
        attached = await docker.post(f"/networks/{network}/connect", json={"Container": info["Id"]})
        return attached.is_success


async def release_network(docker, name):
    network = "net-" + name
    async with NETWORK_LOCK:
        result = await docker.get(f"/networks/{network}")
        if not result.is_success:
            return
        bridge = result.json()
        if bridge.get("Name") != network or (bridge.get("Labels") or {}).get(LABEL) != MANAGER:
            return
        manager = await docker.get(f"/containers/{MANAGER}/json")
        if manager.is_success and manager.json()["Config"].get("Labels", {}).get("ccr-chat.open-terminal.manager") == "true":
            await docker.post(f"/networks/{network}/disconnect", json={"Container": manager.json()["Id"]})
        deleted = await docker.delete(f"/networks/{network}")
        if deleted.status_code not in (200, 204, 404):
            log.warning("Could not release workspace bridge %s (%d)", network, deleted.status_code)


async def create_workspace(docker, request, path):
    name = request.query_params.get("name", "")
    if not NAME.fullmatch(name) or request.query_params.getlist("name") != [name]:
        return deny()
    body = await request.json()
    if not isinstance(body, dict) or body.get("Image") != IMAGE:
        return deny()
    original_host = body.get("HostConfig", {})
    upstream_labels = body.get("Labels", {})
    if (not isinstance(original_host, dict) or not isinstance(upstream_labels, dict)
            or upstream_labels.get("app.kubernetes.io/managed-by") != "terminals"
            or upstream_labels.get("openwebui.com/instance") != name.removeprefix(PREFIX)
            or original_host.get("NetworkMode") != "net-" + name):
        return deny()
    api_key = next(
        (value for value in body.get("Env", []) if re.fullmatch(r"OPEN_TERMINAL_API_KEY=[A-Za-z0-9_-]{32}", value)),
        None,
    )
    if not api_key:
        return deny()

    instance_id = name.removeprefix(PREFIX)
    workspace = DATA / instance_id
    if DATA.is_symlink() or workspace.is_symlink():
        return deny()
    workspace.mkdir(mode=0o700, exist_ok=True)
    labels = {key: value for key, value in upstream_labels.items() if key.startswith("openwebui.com/")}
    labels.update({"app.kubernetes.io/managed-by": "terminals", LABEL: MANAGER})
    config = {
        "Image": IMAGE,
        "User": "1000:1000",
        "Env": [
            api_key,
            "OPEN_TERMINAL_ENABLE_AGENTS=false",
            "OPEN_TERMINAL_ENABLE_BROWSER=false",
            "OPEN_TERMINAL_ENABLE_DESKTOP=false",
            "OPEN_TERMINAL_EXECUTE_TIMEOUT=5",
        ],
        "Labels": labels,
        "HostConfig": {
            "Binds": [f"{HOST_DATA / instance_id}:/home/user"],
            "NetworkMode": "net-" + name,
            "ReadonlyRootfs": True,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges:true"],
            "Memory": limited(original_host.get("Memory"), RAM_LIMIT),
            "NanoCpus": limited(original_host.get("NanoCpus"), CPU_LIMIT),
            "PidsLimit": 256,
            "Tmpfs": {
                "/tmp": "rw,exec,nosuid,nodev,mode=1777",
                "/run": "rw,noexec,nosuid,nodev,mode=1777",
            },
        },
    }
    if ROOTLESS_PODMAN:
        host_config = config["HostConfig"]
        host_config["UsernsMode"] = "keep-id:uid=1000,gid=1000"
        host_config["Binds"] = [f"{HOST_DATA / instance_id}:/home/user:z"]
        host_config["LogConfig"] = {"Type": "journald"}
    if not await ensure_network(docker, name, create=True):
        return JSONResponse({"message": "Workspace network unavailable"}, status_code=503)
    response = await docker.post(path, params={"name": name}, json=config)
    if not response.is_success and response.status_code != 409:
        await release_network(docker, name)
    return response


async def pull_workspace_image(docker, request, path):
    if not IMAGE_TAG or request.query_params.get("fromImage") != IMAGE_REPOSITORY or (
        request.query_params.get("tag") != IMAGE_TAG
    ):
        return deny()
    pull = docker.build_request(
        "POST", path, params={"fromImage": IMAGE_REPOSITORY, "tag": IMAGE_TAG},
        timeout=httpx.Timeout(300, connect=10),
    )
    response = await docker.send(pull, stream=True)
    return StreamingResponse(
        response.aiter_raw(),
        status_code=response.status_code,
        media_type=response.headers.get("content-type"),
        background=BackgroundTask(response.aclose),
    )


async def container_operation(docker, version, method, identifier, suffix):
    inspected = await docker.get(f"{version}/containers/{identifier}/json")
    if inspected.status_code != 200:
        return inspected
    info = inspected.json()
    if not NAME.fullmatch(info.get("Name", "").removeprefix("/")) or (
        info.get("Config", {}).get("Labels", {}).get(LABEL) != MANAGER
    ):
        return deny()
    name = info["Name"].removeprefix("/")
    if method == "GET" and suffix == "/json":
        if info.get("State", {}).get("Running") and not await ensure_network(docker, name):
            return JSONResponse({"message": "Worker network unavailable"}, status_code=503)
        return inspected
    container_id = info["Id"]
    if method == "POST" and suffix == "/start":
        if not await ensure_network(docker, name):
            return deny()
        return await docker.post(f"{version}/containers/{container_id}/start")
    if method == "DELETE" and suffix is None:
        result = await docker.delete(f"{version}/containers/{container_id}", params={"force": "true"})
        if result.is_success:
            await release_network(docker, name)
        return result
    return deny()


@app.api_route("/{api_path:path}", methods=["GET", "HEAD", "POST", "DELETE"])
async def docker_api(request: Request, api_path: str):
    docker = request.app.state.docker
    path = "/" + api_path
    endpoint = API_VERSION.sub("", path)
    version = path[: len(path) - len(endpoint)]
    method = request.method
    try:
        if method in ("GET", "HEAD") and endpoint in ("/_ping", "/version", f"/images/{IMAGE}/json"):
            result = await docker.request(method, path)
        elif method == "GET" and endpoint == "/containers/json":
            filters = json.dumps({"label": [f"{LABEL}={MANAGER}"], "status": ["running"]})
            result = await docker.get(path, params={"filters": filters})
        elif method == "POST" and endpoint == "/containers/create":
            result = await create_workspace(docker, request, path)
        elif method == "POST" and endpoint == "/images/create":
            return await pull_workspace_image(docker, request, path)
        elif match := CONTAINER.fullmatch(endpoint):
            result = await container_operation(docker, version, method, *match.groups())
        else:
            return deny()
    except (ValueError, TypeError, AttributeError):
        return JSONResponse({"message": "Invalid Docker request"}, status_code=400)
    except (OSError, httpx.RequestError) as error:
        log.warning("Engine request %s %s failed (%s): %s", method, endpoint, type(error).__name__, error)
        return JSONResponse({"message": "Local Docker request failed"}, status_code=502)
    if isinstance(result, Response):
        return result
    headers = {
        key: result.headers[key]
        for key in ("content-type", "api-version", "docker-experimental", "ostype")
        if key in result.headers
    }
    return Response(content=result.content, status_code=result.status_code, headers=headers)
