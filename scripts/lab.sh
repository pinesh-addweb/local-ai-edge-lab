#!/usr/bin/env bash
# Start / stop the lab: Ollama (AI engine) + chat/ESP32 server.
#   bash scripts/lab.sh start|stop|restart|status|logs|ollama
set -uo pipefail
. "$(dirname "$0")/lib.sh"

start_ollama() {
  if ollama_up; then c_ok "Ollama running ($OLLAMA_URL)"; return 0; fi
  [ -n "$OLLAMA_BIN" ] || { c_err "Ollama not installed: run  make setup"; return 1; }
  # low CPU priority (nice): the desktop stays responsive while a model thinks
  nohup nice -n "${LAB_NICE:-10}" "$OLLAMA_BIN" serve >> "$RUN_DIR/ollama.log" 2>&1 &
  echo $! > "$RUN_DIR/ollama.pid"
  wait_for ollama_up 30 && c_ok "Ollama started ($OLLAMA_URL)" || { c_err "Ollama failed: see .run/ollama.log"; return 1; }
}

start_server() {
  if server_up; then c_ok "Server running: http://localhost:$PORT"; return 0; fi
  nohup python3 "$ROOT/pi-server/server.py" >> "$RUN_DIR/server.log" 2>&1 &
  echo $! > "$RUN_DIR/server.pid"
  wait_for server_up 15 && c_ok "Server started: http://localhost:$PORT  (LAN: http://$(hostname -I 2>/dev/null | awk '{print $1}'):$PORT)" \
    || { c_err "Server failed: see .run/server.log"; return 1; }
}

stop_one() {  # only stops processes this script started (pid file), never others
  local f="$RUN_DIR/$1.pid"
  if [ -f "$f" ] && kill -0 "$(cat "$f")" 2>/dev/null; then
    kill "$(cat "$f")" && c_ok "stopped $1"
  else
    c_warn "$1 not started by lab.sh (nothing to stop)"
  fi
  rm -f "$f"
}

status() {
  ollama_up && c_ok "Ollama   $OLLAMA_URL  ($("$OLLAMA_BIN" --version 2>/dev/null | grep -o '[0-9.]*$'))" || c_warn "Ollama   not running"
  server_up && c_ok "Server   http://localhost:$PORT" || c_warn "Server   not running"
  if ollama_up; then
    echo "Models in RAM:"; curl -s "$OLLAMA_URL/api/ps" | python3 -c "import sys,json;[print('  ',m['name'],round(m['size']/1e9,1),'GB') for m in json.load(sys.stdin)['models']] or print('   (none)')"
  fi
  [ -f "$ROOT/rag-index.json" ] && python3 -c "import json;d=json.load(open('$ROOT/rag-index.json'));print('Doc index:',len(d['items']),'chunks from',len({i['src'] for i in d['items']}),'files')" || c_warn "Doc index: none (make index)"
  free -h | awk '/Mem:/{print "RAM available: "$7}'
}

case "${1:-status}" in
  start)   start_ollama && start_server ;;
  ollama)  start_ollama ;;
  stop)    stop_one server; stop_one ollama ;;
  restart) stop_one server; sleep 1; start_ollama && start_server ;;
  status)  status ;;
  logs)    tail -n 30 -f "$RUN_DIR"/*.log ;;
  *) echo "usage: $0 start|stop|restart|status|logs"; exit 1 ;;
esac
