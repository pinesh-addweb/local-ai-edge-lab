#!/usr/bin/env bash
# Codespaces, at every start: run behind the Codespaces proxy and open port 8080 to the internet.
#  - BEHIND_PROXY=1: every visitor comes in through GitHub's proxy, so nobody counts as "this computer":
#    everyone must sign up / log in, and the owner-only features are not reachable without the owner account.
#  - ALLOWED_HOSTS: only this codespace's own address is accepted (DNS-rebinding protection stays on).
cd "$(dirname "$0")/.."
host="${CODESPACE_NAME}-8080.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
python3 - "$host" <<'PY'
import sys
sys.path.insert(0, "pi-server")
import settings
settings.write_env({"BEHIND_PROXY": "1", "BIND": "127.0.0.1", "ACCOUNTS": "1", "ALLOWED_HOSTS": sys.argv[1]})
PY
make start
if gh codespace ports visibility 8080:public -c "$CODESPACE_NAME" >/dev/null 2>&1; then
  echo "Public test URL: https://$host   (sign up first: the first account is the owner)"
else
  echo "Open the PORTS tab → right-click 8080 → Port Visibility → Public. Then: https://$host"
fi
