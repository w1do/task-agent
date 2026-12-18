#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PORT="${CRM_E2E_API_PORT:-18080}"
TMP_DIR="$(mktemp -d /tmp/crm-e2e-XXXXXX)"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT INT TERM

export DATABASE_URL="sqlite+aiosqlite:///$TMP_DIR/crm.db"
export CRM_SECRET_KEY="${CRM_SECRET_KEY:-e2e-secret-key}"
export CRM_SUPERADMIN_EMAIL="${CRM_SUPERADMIN_EMAIL:-admin@example.com}"
export CRM_SUPERADMIN_PASSWORD="${CRM_SUPERADMIN_PASSWORD:-admin12345}"
export CRM_MCP_API_KEY="${CRM_MCP_API_KEY:-e2e-mcp-api-key}"
export CRM_BACKUP_DIR="$TMP_DIR/backups"
export CRM_RATE_LIMIT_ENABLED=false
export CRM_LOG_LEVEL="${CRM_LOG_LEVEL:-WARNING}"

cd "$ROOT/backend"
uv run crm init >/dev/null
exec uv run uvicorn crm_core.main:app --host 127.0.0.1 --port "$PORT"
