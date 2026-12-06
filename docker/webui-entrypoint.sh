#!/bin/sh
set -eu
umask 077

: "${CCR_CLIENT_KEY:?Set CCR_CLIENT_KEY in the runtime environment}"
export OPENAI_API_KEYS="$CCR_CLIENT_KEY"
python - --sync-runtime-key < /opt/ccr-webui/configure_webui.py

exec "$@"
