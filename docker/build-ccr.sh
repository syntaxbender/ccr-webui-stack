#!/usr/bin/env bash
set -euo pipefail

image=${1:?Pass the CCR image tag}
ccr_revision=6efb2304110943782ddd501ba985c2b2f29efb9a
gateway_revision=0a2c0abd48d2144ed0ac2ce4d954a661c51ffcb1
stack=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
node_image=node:22-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e
build_dir=$(mktemp -d)
trap 'rm -rf -- "$build_dir"' EXIT

checkout_revision() {
  local repository=$1 revision=$2 directory=$3
  git init --quiet "$directory"
  git -C "$directory" fetch --quiet --depth=1 "$repository" "$revision"
  git -C "$directory" checkout --quiet --detach FETCH_HEAD
}

ccr_dir="$build_dir/ccr"
gateway_dir="$build_dir/gateway"
checkout_revision https://github.com/syntaxbender/claude-code-router.git "$ccr_revision" "$ccr_dir"
checkout_revision https://github.com/The-NeXT-AI/ai-gateway.git "$gateway_revision" "$gateway_dir"

# Match CCR's release build, including the gateway source patches in release order.
git -C "$gateway_dir" apply \
  "$ccr_dir/build/patches/ai-gateway-stream-terminal-error.patch" \
  "$ccr_dir/build/patches/ai-gateway-native-safeguards.patch"
gateway_packages="$ccr_dir/docker/local-ai-gateway"
mkdir -p "$gateway_packages"
docker run --rm --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$gateway_dir,dst=/gateway" \
  --mount "type=bind,src=$gateway_packages,dst=/packages" \
  --workdir /gateway --env npm_config_cache=/tmp/npm-cache \
  "$node_image" sh -ec 'npm ci && npm run build && npm pack --ignore-scripts --pack-destination /packages'

docker build --pull --platform linux/amd64 \
  --label org.opencontainers.image.source=https://github.com/syntaxbender/ccr-webui-stack \
  --label org.opencontainers.image.revision="$ccr_revision" \
  --build-arg "NODE_IMAGE=$node_image" --build-arg "RUNTIME_NODE_IMAGE=$node_image" \
  -t "ccr-source:$ccr_revision" "$ccr_dir"
docker build -f "$stack/Dockerfile.ccr-runtime" --build-arg "CCR_BUILD=ccr-source:$ccr_revision" \
  -t "$image" "$stack"
