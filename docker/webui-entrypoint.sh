#!/bin/sh
set -eu
umask 077

OPENAI_API_KEYS=$(cat /run/secrets/ccr_client_key)
if [ -z "$OPENAI_API_KEYS" ]; then
    printf '%s\n' 'The CCR client key is empty.' >&2
    exit 1
fi
export OPENAI_API_KEYS

exec "$@"
