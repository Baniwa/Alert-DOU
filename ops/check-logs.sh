#!/usr/bin/env bash
# Sends a fake CPF through nginx and Postgres and fails if either one logs it.
set -euo pipefail
cd "$(dirname "$0")/.."
CPF=00000000191
trap 'docker rm -f log-web log-db log-api >/dev/null 2>&1; docker network rm log-net >/dev/null 2>&1' EXIT

docker network create log-net >/dev/null
docker run -d --name log-api --network log-net --network-alias api python:3.12-alpine python -m http.server 8000 >/dev/null
docker run -d --name log-web --network log-net -p 18011:80 -v "$PWD/ops/nginx.conf:/etc/nginx/conf.d/default.conf:ro" nginx:1.27-alpine >/dev/null
DB_COMMAND=$(docker compose -f docker-compose.yml config --format json | python3 -c 'import json,sys; print(" ".join(json.load(sys.stdin)["services"]["db"]["command"]))')
docker run -d --name log-db -e POSTGRES_PASSWORD=test postgres:16.3-alpine $DB_COMMAND >/dev/null

for _ in $(seq 30); do curl -s -o /dev/null http://127.0.0.1:18011/api/ && break; sleep 1; done
for _ in $(seq 30); do docker exec log-db pg_isready -q -h 127.0.0.1 -U postgres && break; sleep 1; done

curl -s -o /dev/null -H "Referer: http://x/?q=$CPF" "http://127.0.0.1:18011/api/editions/search?q=$CPF"
docker stop log-api >/dev/null
curl -s -o /dev/null -w "with the API down: %{http_code}\n" "http://127.0.0.1:18011/api/editions/search?q=$CPF"
docker exec log-db psql -h 127.0.0.1 -U postgres -c "select missing_function('$CPF')" >/dev/null 2>&1 || true

WEB=$(docker logs log-web 2>&1); DB=$(docker logs log-db 2>&1)
grep -q "/api/editions/search" <<<"$WEB" || { echo "nginx did not log the request"; exit 1; }
grep -q "missing_function" <<<"$DB" || { echo "Postgres did not log the error"; exit 1; }
if grep -q "$CPF" <<<"$WEB$DB"; then echo "CPF found in the logs"; exit 1; fi
echo "no CPF in the nginx or Postgres logs"
