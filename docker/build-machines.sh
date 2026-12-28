#!/usr/bin/env bash
set -euo pipefail

engine=${1:-docker}
revision=18fa41b87934e0c4ac5535399febc479d5ccec44
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
git init --quiet "$dir"
git -C "$dir" fetch --quiet --depth=1 https://github.com/syntaxbender/terminals.git "$revision"
git -C "$dir" checkout --quiet --detach FETCH_HEAD
"$engine" build --label org.opencontainers.image.revision="$revision" \
  --label org.opencontainers.image.source=https://github.com/syntaxbender/ccr-webui-stack \
  -f "$dir/Dockerfile.stack" -t localhost/ccr-machines:18fa41b "$dir"
