#!/bin/sh
#
# stop-ifbeam-mcp.sh -- stop the HTTP MCP server started by start-ifbeam-mcp.sh.
# Sends SIGTERM, waits up to 10 s, then SIGKILL; removes the pid file.
#
# Usage: ./stop-ifbeam-mcp.sh [--force]
#   --force   send SIGKILL immediately

set -eu
here=$(cd "$(dirname "$0")" && pwd)
pidfile="$here/run/ifbeam-mcp.pid"
force=no
[ "${1:-}" = "--force" ] && force=yes
[ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ] && { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0; }
if [ ! -f "$pidfile" ]; then
    echo "ifbeam-mcp is not running (no $pidfile)"; exit 0
fi
pid=$(cat "$pidfile")
if ! kill -0 "$pid" 2>/dev/null; then
    echo "stale pid file (pid $pid not running); removing"; rm -f "$pidfile"; exit 0
fi
if [ "$force" = yes ]; then
    kill -KILL "$pid"
else
    kill -TERM "$pid"
    i=0
    while kill -0 "$pid" 2>/dev/null && [ $i -lt 10 ]; do sleep 1; i=$((i + 1)); done
    if kill -0 "$pid" 2>/dev/null; then
        echo "pid $pid did not exit after 10 s; sending SIGKILL"
        kill -KILL "$pid" 2>/dev/null || true
    fi
fi
rm -f "$pidfile"
echo "ifbeam-mcp stopped (pid $pid)"
