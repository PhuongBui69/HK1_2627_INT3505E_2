#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"

tmp=$(mktemp -d)
http_pid=
https_pid=
cleanup() {
  result=$?
  if [[ $result -ne 0 ]]; then
    cat "$tmp/"*.log >&2 2>/dev/null || true
  fi
  for pid in "$http_pid" "$https_pid"; do
    if [[ -n "$pid" ]]; then
      kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
  rm -rf -- "$tmp"
}
trap cleanup EXIT

http_port=${HTTP_PORT:-18081}
https_port=${HTTPS_PORT:-18443}
http="http://localhost:$http_port"
https="https://localhost:$https_port"
export APP_DB="$tmp/social.sqlite3" FORCE_HTTPS=1 ENABLE_METRICS=0 RATELIMIT_STORAGE_URI=memory://
unset JWT_SECRET
if python -c 'from app import create_app; create_app()' > "$tmp/startup.log" 2>&1; then
  echo "Expected startup to fail when JWT_SECRET is missing." >&2
  exit 1
fi
grep -q 'JWT_SECRET must contain at least 32 bytes' "$tmp/startup.log"
echo "[Secrets] Startup failed closed without JWT_SECRET"

export JWT_SECRET
JWT_SECRET=$(openssl rand -hex 32)
for user in alice bob; do
  password=$(openssl rand -hex 24)
  printf '%s\n%s\n' "$password" "$password" |
    flask --app 'app:create_app()' add-user "$user@example.com" "$user" > "$tmp/$user.log"
  printf '{"email":"%s@example.com","password":"%s"}' "$user" "$password" > "$tmp/$user.json"
done
unset password

openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext subjectAltName=DNS:localhost -keyout "$tmp/server.key" -out "$tmp/server.pem" \
  > "$tmp/cert.log" 2>&1
gunicorn -b "127.0.0.1:$http_port" --forwarded-allow-ips '' 'app:create_app()' > "$tmp/http.log" 2>&1 &
http_pid=$!
gunicorn -b "127.0.0.1:$https_port" --forwarded-allow-ips '' \
  --certfile "$tmp/server.pem" --keyfile "$tmp/server.key" 'app:create_app()' > "$tmp/https.log" 2>&1 &
https_pid=$!

curl_http=(curl -sS --max-time 4 --resolve "localhost:$http_port:127.0.0.1")
curl_https=(curl -sS --max-time 4 --resolve "localhost:$https_port:127.0.0.1" --cacert "$tmp/server.pem")
"${curl_http[@]}" --retry 10 --retry-connrefused --retry-delay 1 -f "$http/livez" >/dev/null 2>"$tmp/http-wait.log"
"${curl_https[@]}" --retry 10 --retry-connrefused --retry-delay 1 -f "$https/livez" >/dev/null 2>"$tmp/https-wait.log"

expect() {
  expected=$1
  label=$2
  shift 2
  status=$("$@" -D "$tmp/headers" -o "$tmp/response" -w '%{http_code}')
  if [[ $status != "$expected" ]]; then
    printf '%s expected HTTP %s, got %s\n' "$label" "$expected" "$status" >&2
    exit 1
  fi
  printf '%-47s HTTP %s\n' "$label" "$status"
}

expect 301 '[Talisman] Redirect plain HTTP to HTTPS' "${curl_http[@]}" "$http/auth/login"
grep -Eai '^location: https://' "$tmp/headers" | tr -d '\r'
expect 301 '[Talisman] Ignore untrusted forwarded scheme' \
  "${curl_http[@]}" -H 'X-Forwarded-Proto: https' "$http/auth/login"

expect 200 '[Talisman/JWT] Login over verified TLS' "${curl_https[@]}" \
  -H 'Content-Type: application/json' --data-binary @"$tmp/alice.json" "$https/auth/login"
for header in Strict-Transport-Security Content-Security-Policy X-Content-Type-Options X-Frame-Options Cache-Control; do
  grep -Eai "^$header: " "$tmp/headers" | tr -d '\r'
done
python -c 'import json, sys; print("Authorization: Bearer", json.load(sys.stdin)["access_token"])' \
  < "$tmp/response" > "$tmp/alice.header"
python - "$tmp/alice.header" <<'PY' > "$tmp/expired.header"
import os
import sys
import time
from pathlib import Path

import jwt

from app import AUDIENCE, ISSUER

secret = os.environ["JWT_SECRET"]
token = Path(sys.argv[1]).read_text().split()[-1]
claims = jwt.decode(token, secret, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE)
claims["iat"] = int(time.time()) - 901
claims["exp"] = int(time.time()) - 1
print("Authorization: Bearer", jwt.encode(claims, secret, algorithm="HS256"))
PY

valid='{"content":"Bai viet mau","visibility":"private"}'
for condition in missing invalid expired; do
  auth=()
  if [[ $condition == invalid ]]; then
    auth=(-H 'Authorization: Bearer invalid-token')
  elif [[ $condition == expired ]]; then
    auth=(-H @"$tmp/expired.header")
  fi
  expect 401 "[JWT] Reject $condition access token" "${curl_https[@]}" "${auth[@]}" \
    -H 'Content-Type: application/json' -d "$valid" "$https/posts"
done

expect 400 '[Validation] Reject wrong type and extra field' "${curl_https[@]}" \
  -H @"$tmp/alice.header" -H 'Content-Type: application/json' \
  -d '{"content":42,"visibility":"private","author_id":"other"}' "$https/posts"
expect 201 '[Validation/JWT] Accept valid post' "${curl_https[@]}" \
  -H @"$tmp/alice.header" -H 'Content-Type: application/json' -d "$valid" "$https/posts"
post_path=$(awk 'tolower($1)=="location:" {print $2}' "$tmp/headers" | tr -d '\r')

expect 200 '[CRUD] Read own private post' "${curl_https[@]}" -H @"$tmp/alice.header" "$https$post_path"
expect 200 '[CRUD] Update own private post' "${curl_https[@]}" -X PATCH -H @"$tmp/alice.header" \
  -H 'Content-Type: application/json' -d '{"content":"Da cap nhat"}' "$https$post_path"
expect 200 '[Authz] Login as a second user' "${curl_https[@]}" \
  -H 'Content-Type: application/json' --data-binary @"$tmp/bob.json" "$https/auth/login"
python -c 'import json, sys; print("Authorization: Bearer", json.load(sys.stdin)["access_token"])' \
  < "$tmp/response" > "$tmp/bob.header"
expect 404 '[Authz] Deny access to another private post' "${curl_https[@]}" \
  -H @"$tmp/bob.header" "$https$post_path"
expect 204 '[CRUD] Delete own post' "${curl_https[@]}" -X DELETE -H @"$tmp/alice.header" "$https$post_path"

# The 400 and 201 above used two slots for Alice's write quota.
for ((attempt = 3; attempt <= 10; attempt++)); do
  expect 201 "[Rate limit/user] POST $attempt of 10" "${curl_https[@]}" -H @"$tmp/alice.header" \
    -H 'Content-Type: application/json' -d "$valid" "$https/posts"
done
expect 429 '[Rate limit/user] Reject POST 11 for Alice' "${curl_https[@]}" -H @"$tmp/alice.header" \
  -H 'Content-Type: application/json' -d "$valid" "$https/posts"
grep -Eai '^(retry-after|x-ratelimit-(limit|remaining)): ' "$tmp/headers" | tr -d '\r'
expect 201 '[Rate limit/user] Bob still has quota' "${curl_https[@]}" -H @"$tmp/bob.header" \
  -H 'Content-Type: application/json' -d "$valid" "$https/posts"

# The two previous logins used this IP's first two slots.
for ((attempt = 3; attempt <= 5; attempt++)); do
  expect 200 "[Rate limit/IP] Login $attempt of 5" "${curl_https[@]}" \
    -H 'Content-Type: application/json' --data-binary @"$tmp/alice.json" "$https/auth/login"
done
expect 429 '[Rate limit/IP] Reject login 6 for same IP' "${curl_https[@]}" \
  -H 'Content-Type: application/json' --data-binary @"$tmp/bob.json" "$https/auth/login"
echo 'All curl checks passed.'
