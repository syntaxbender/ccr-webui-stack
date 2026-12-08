"""Expose the Docker operations needed by the local Open Terminal orchestrator."""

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
NETWORK = "ccr-machines-workspaces"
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


async def create_workspace(docker, request, path):
    name = request.query_params.get("name", "")
    if not NAME.fullmatch(name):
        return deny()
    body = await request.json()
    if not isinstance(body, dict) or body.get("Image") != IMAGE:
        return deny()
    original_host = body.get("HostConfig", {})
    upstream_labels = body.get("Labels", {})
    if upstream_labels.get("app.kubernetes.io/managed-by") != "terminals":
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
    labels.update({"app.kubernetes.io/managed-by": "terminals", LABEL: "true"})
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
            "NetworkMode": NETWORK,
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
    return await docker.post(path, params={"name": name}, json=config)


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
        info.get("Config", {}).get("Labels", {}).get(LABEL) != "true"
    ):
        return deny()
    if method == "GET" and suffix == "/json":
        # Podman can report "bridge" for a named network. Terminals uses
        # Docker's network name here to route directly to the worker.
        if ROOTLESS_PODMAN and NETWORK in info.get("NetworkSettings", {}).get("Networks", {}):
            info["HostConfig"]["NetworkMode"] = NETWORK
            return JSONResponse(info)
        return inspected
    container_id = info["Id"]
    if method == "POST" and suffix == "/start":
        return await docker.post(f"{version}/containers/{container_id}/start")
    if method == "DELETE" and suffix is None:
        return await docker.delete(f"{version}/containers/{container_id}", params={"force": "true"})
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
            filters = json.dumps({"label": [f"{LABEL}=true"], "status": ["running"]})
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
