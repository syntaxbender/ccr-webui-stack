#!/bin/sh
set -eu
umask 077

if [ "$(id -u)" = 0 ] || [ ! -w /app/backend/data ]; then
    echo "WebUI needs a writable data volume owned by UID 1000. See DEPLOY.md." >&2
    exit 1
fi
: "${CCR_CLIENT_KEY:?Set CCR_CLIENT_KEY in the runtime environment}"
# umask only affects new files. Protect existing SQLite volumes after migration too.
chmod 0700 /app/backend/data
for file in /app/backend/data/webui.db /app/backend/data/webui.db-wal /app/backend/data/webui.db-shm /app/backend/data/.webui_secret_key; do
    if [ -f "$file" ] && [ ! -L "$file" ]; then
        chmod 0600 "$file"
    fi
done
export OPENAI_API_KEYS="$CCR_CLIENT_KEY"
python - --sync-runtime-key < /opt/ccr-webui/configure_webui.py

exec "$@"
