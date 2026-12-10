# MCP server (`ifbeam-mcp`)

A read-only Model Context Protocol server (20 tools) over the same library. Every tool
carries `readOnlyHint: true`; nothing can change server state.

## Registration (project scope)

`.mcp.json` in the repository root registers the stdio server for Claude
Code sessions started in this directory:

```json
{"mcpServers": {"ifbeam": {"type": "stdio",
  "command": "${CLAUDE_PROJECT_DIR:-.}/venv/bin/ifbeam-mcp",
  "env": {"IFBEAM_CONFIG": "${CLAUDE_PROJECT_DIR:-.}/config/ifbeam.yaml"}}}}
```

Run `./bootstrap.sh` first so `venv/bin/ifbeam-mcp` exists; Claude Code asks
once to approve project MCP servers. The skills in `.claude/skills/`
(`ifbeam-mcp`, `ifbeam-data`, `ifbeam-pot`, `ifbeam-status`,
`ifbeam-catalog`, `ifbeam-embed`) are picked up from the same directory.
Nothing is installed in the user-level configuration.

To use it from another directory, run there:
`claude mcp add ifbeam -- /path/to/Fermi-IFBeam-AccessLib/venv/bin/ifbeam-mcp`.

## HTTP transport

```sh
./start-ifbeam-mcp.sh --port 8765      # http://127.0.0.1:8765/mcp, log run/ifbeam-mcp.log
./stop-ifbeam-mcp.sh
venv/bin/ifbeam-mcp --transport streamable-http --host 127.0.0.1 --port 8765
```

## Tools

| Tool | Arguments | Notes |
|---|---|---|
| `ifbeam_get_variable` | variable, event, time? | `found: false` when absent |
| `ifbeam_get_series` | variable, event, t0, t1?, bin_seconds?, max_points?, output_file? | rows + stats |
| `ifbeam_series_stats` | variable, event, t0, t1?, threshold?, element? | no rows; POT/uptime |
| `ifbeam_get_bundle` | bundle, time?, devices? | snapshot |
| `ifbeam_get_bundle_series` | bundle, t0, t1?, devices?, max_rows?, output_file? | > 6 h requires output_file |
| `ifbeam_event_snapshot` | event, time?, devices?, max_rows? | |
| `ifbeam_list_event_devices` | event, pattern? | name, units, length |
| `ifbeam_last_event_time` | event | age in seconds |
| `ifbeam_collector_status` | detail?, stale_after? | summary / heartbeats / processes / files / events / replication |
| `ifbeam_data_quality` | window?, event? | data loss, logger cross-check, out-of-time |
| `ifbeam_spill_time` | time?, spill_type?, beamline? | beam monitor |
| `ifbeam_list_bundles` | pattern?, group?, event? | SSO |
| `ifbeam_get_bundle_definition` | name | SSO |
| `ifbeam_bundle_history` | name | SSO |
| `ifbeam_list_events` | | SSO, falls back to the static table |
| `ifbeam_spill_dump_info` | path, token_file?, allow_shifted? | darpa-spill-dump summary |
| `ifbeam_calibrate_spills` | path, token_file?, allow_shifted?, types? | fitted vs configured offsets |
| `ifbeam_match_spills` | path, token_file?, allow_shifted?, types?, devices?, default_devices?, bundle?, snapshot?, use_fitted?, max_rows?, output_file? | per-spill IFBeam match + data ([SPILLS.md](SPILLS.md)) |
| `ifbeam_parse_time` | time_text | shows epoch/UTC/Chicago |
| `ifbeam_current_context` | | version, settings, host reachability |

## Result size control

Rows are capped at `mcp_max_rows` (2000; `--max-rows`,
`IFBEAM_MCP_MAX_ROWS`) by even thinning; a `note` field reports it.
`output_file` (`.csv`, `.json`, `.jsonl`) writes every row on the local disk
and returns only a summary. Errors are returned as `{"error": ...}` objects
rather than protocol errors, so the model can read and react to them.

## SDK compatibility

The server uses `mcp.server.mcpserver.MCPServer` (mcp ≥ 2) and falls back to
`mcp.server.fastmcp.FastMCP` (mcp 1.x). Tested with mcp 2.3.0 on Python 3.12.
