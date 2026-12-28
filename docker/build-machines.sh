#!/usr/bin/env bash
set -euo pipefail

engine=${1:-docker}
revision=9ec1d352f4635d8ed5dfff60e442ed5ea1cc3be1
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
git init --quiet "$dir"
git -C "$dir" fetch --quiet --depth=1 https://github.com/syntaxbender/terminals.git "$revision"
git -C "$dir" checkout --quiet --detach FETCH_HEAD
"$engine" build --label org.opencontainers.image.revision="$revision" \
  -f "$dir/Dockerfile.stack" -t localhost/ccr-machines:9ec1d35 "$dir"
