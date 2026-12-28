#!/usr/bin/env bash
set -euo pipefail
image=${1:-ccr-build-ccr}
name="ccr-startup-$RANDOM-$$"
trap 'docker rm -fv "$name" >/dev/null 2>&1 || true' EXIT
status=0
docker run --rm --network none "$image" true >/dev/null 2>&1 || status=$?
test "$status" = 64
export CCR_WEB_AUTH_TOKEN
CCR_WEB_AUTH_TOKEN=$(openssl rand -hex 32)
docker run --network none --name "$name" -d -e CCR_WEB_AUTH_TOKEN "$image" nginx -g 'daemon off;' >/dev/null
for attempt in {1..20}; do
  if docker exec "$name" node -e '
    fetch("http://127.0.0.1:8080/?ccr_web_token=" + process.env.CCR_WEB_AUTH_TOKEN)
      .then(r => process.exit(r.ok ? 0 : 1))' 2>/dev/null; then
    break
  fi
  sleep 1
done
docker exec "$name" test -s /var/log/nginx/access.log
docker exec "$name" sh -ec '! grep -Fq "$CCR_WEB_AUTH_TOKEN" /var/log/nginx/access.log'
logs=$(docker logs "$name" 2>&1)
[[ $logs != *"$CCR_WEB_AUTH_TOKEN"* && $logs != *ccr_web_token=* ]]
echo "CCR rejected missing credentials and kept the test token out of startup and access logs."
