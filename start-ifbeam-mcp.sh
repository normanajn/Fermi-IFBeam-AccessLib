#!/bin/sh
#
# start-ifbeam-mcp.sh -- bootstrap the venv and start the IFBeam MCP server
# over streamable HTTP in the background (Claude Code itself launches the
# stdio server from .mcp.json; use this for HTTP clients).
#
# Usage: ./start-ifbeam-mcp.sh [--port N] [--host H] [--foreground] [--no-bootstrap]
#   --port N        listen port (default $IFBEAM_MCP_PORT or 8765)
#   --host H        listen address (default $IFBEAM_MCP_HOST or 127.0.0.1)
#   --foreground    run in the foreground instead of the background
#   --no-bootstrap  do not create/update the venv first
# Logs: run/ifbeam-mcp.log   PID: run/ifbeam-mcp.pid

set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "$here"
port=${IFBEAM_MCP_PORT:-8765}
host=${IFBEAM_MCP_HOST:-127.0.0.1}
fg=no
boot=yes
while [ $# -gt 0 ]; do
    case "$1" in
        --port) port="$2"; shift ;;
        --host) host="$2"; shift ;;
        --foreground) fg=yes ;;
        --no-bootstrap) boot=no ;;
        -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done
mkdir -p run
pidfile="$here/run/ifbeam-mcp.pid"
if [ -f "$pidfile" ] && kill -0 "$(cat "$pidfile")" 2>/dev/null; then
    echo "ifbeam-mcp already running (pid $(cat "$pidfile"))"; exit 0
fi
[ "$boot" = yes ] && "$here/bootstrap.sh" --no-test >/dev/null
bin="$here/venv/bin/ifbeam-mcp"
[ -x "$bin" ] || bin="$here/venv/Scripts/ifbeam-mcp.exe"
if [ "$fg" = yes ]; then
    exec "$bin" --transport streamable-http --host "$host" --port "$port" --pid-file "$pidfile"
fi
nohup "$bin" --transport streamable-http --host "$host" --port "$port" --pid-file "$pidfile" \
    >>"$here/run/ifbeam-mcp.log" 2>&1 &
sleep 2
if [ -f "$pidfile" ] && kill -0 "$(cat "$pidfile")" 2>/dev/null; then
    echo "ifbeam-mcp running: http://$host:$port/mcp (pid $(cat "$pidfile"), log run/ifbeam-mcp.log)"
else
    echo "ifbeam-mcp failed to start; see run/ifbeam-mcp.log" >&2; exit 1
fi
