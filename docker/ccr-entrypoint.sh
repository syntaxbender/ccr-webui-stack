#!/bin/sh
set -eu
# The upstream entrypoint prints a login URL when it generates a token.
CCR_WEB_AUTH_TOKEN=${CCR_WEB_AUTH_TOKEN:-}
if [ "${#CCR_WEB_AUTH_TOKEN}" -lt 32 ]; then
    echo "Set CCR_WEB_AUTH_TOKEN to a long random secret (at least 32 characters)." >&2
    exit 64
fi
exec /usr/local/bin/ccr-docker-entrypoint "$@"
