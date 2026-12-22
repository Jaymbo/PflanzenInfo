#!/bin/sh
set -eu
mkdir -p /app/shared_data
# Optionaler geheimer URL-Pfad für ChatGPT: PFLANZEN_MCP_PATH=/mcp/<geheim>
MCP_PATH="${PFLANZEN_MCP_PATH:-/mcp}"
exec python3 /app/pflanzen_mcp.py \
  --http \
  --host 0.0.0.0 \
  --port "${PFLANZEN_PORT:-8766}" \
  --path "$MCP_PATH" \
  --data-file /app/data/flora_austriaca_full.json \
  --list-file "$PFLANZEN_LIST_FILE" \
  --state-file "$PFLANZEN_STATE_FILE" \
  --static-dir /app
