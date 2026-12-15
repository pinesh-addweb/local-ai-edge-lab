#!/usr/bin/env bash
# Codespaces, at every start: run behind the Codespaces proxy and open port 8080 to the internet.
#  - BEHIND_PROXY=1: every visitor comes in through GitHub's proxy, so nobody counts as "this computer":
#    everyone must sign up / log in, and the owner-only features are not reachable without the owner account.
#  - ALLOWED_HOSTS: only this codespace's own address is accepted (DNS-rebinding protection stays on).
cd "$(dirname "$0")/.."
host="${CODESPACE_NAME}-8080.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
#  - web search: SearXNG in Docker (full web: rates, prices, news). Without Docker it stays on Wikipedia only,
#    which knows general facts but no bank rates or news ("web: no results").
search="wikipedia"
if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
  if ! docker ps --format '{{.Names}}' | grep -qx searxng; then
    docker rm -f searxng >/dev/null 2>&1 || true
    docker run -d --name searxng --restart unless-stopped -p 127.0.0.1:8888:8080 \
      -v "$PWD/home-server/searxng/settings.yml:/etc/searxng/settings.yml:ro" \
      -e SEARXNG_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(24))')" \
      -e SEARXNG_BASE_URL=http://localhost:8888/ searxng/searxng:latest >/dev/null && echo "SearXNG web search started"
  fi
  for _ in $(seq 1 30); do curl -sf "http://127.0.0.1:8888/search?q=test&format=json" >/dev/null && { search="searxng"; break; }; sleep 2; done
fi
[ "$search" = searxng ] || echo "Web search: Wikipedia only (rebuild the codespace for Docker + SearXNG: full web search)"
python3 - "$host" "$search" <<'PY'
import sys
sys.path.insert(0, "pi-server")
import settings
settings.write_env({"BEHIND_PROXY": "1", "BIND": "127.0.0.1", "ACCOUNTS": "1", "ALLOWED_HOSTS": sys.argv[1],
                    "WEB_SEARCH": sys.argv[2], "SEARXNG_URL": "http://localhost:8888"})
PY
make start
if gh codespace ports visibility 8080:public -c "$CODESPACE_NAME" >/dev/null 2>&1; then
  echo "Public test URL: https://$host   (sign up first: the first account is the owner)"
else
  echo "Open the PORTS tab → right-click 8080 → Port Visibility → Public. Then: https://$host"
fi
