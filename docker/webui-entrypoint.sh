#!/bin/sh
set -eu
umask 077

if [ "$(id -u)" = 0 ] || [ ! -w /app/backend/data ]; then
    echo "WebUI needs a writable data volume owned by UID 1000. See DEPLOY.md." >&2
    exit 1
fi
: "${CCR_CLIENT_KEY:?Set CCR_CLIENT_KEY in the runtime environment}"
export OPENAI_API_KEYS="$CCR_CLIENT_KEY"
python - --sync-runtime-key < /opt/ccr-webui/configure_webui.py

exec "$@"
