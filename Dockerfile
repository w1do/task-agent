FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

RUN groupadd --gid 1000 crm \
    && useradd --uid 1000 --gid crm --create-home --home-dir /home/crm --shell /usr/sbin/nologin crm

FROM base AS backend-build

WORKDIR /app/backend

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/crm_core ./crm_core
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
RUN uv sync --frozen --no-dev

FROM base AS backend

ENV PATH="/app/backend/.venv/bin:$PATH" \
    CRM_FIELD_MODULES_DIR=/app/field_modules

WORKDIR /app/backend

COPY --from=backend-build /app/backend /app/backend
COPY field_modules /app/field_modules

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*

RUN mkdir -p /data /backups /attachments \
    && chown -R crm:crm /app /data /backups /attachments

USER crm

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]

CMD ["uvicorn", "crm_core.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM base AS mcp-build

WORKDIR /app

COPY mcp_server/pyproject.toml mcp_server/uv.lock ./mcp_server/
COPY backend/pyproject.toml backend/uv.lock ./backend/
COPY backend/crm_core ./backend/crm_core
COPY backend/crm_domain ./backend/crm_domain
RUN cd /app/mcp_server && uv sync --frozen --no-dev --no-install-project

COPY mcp_server/crm_mcp ./mcp_server/crm_mcp
RUN cd /app/mcp_server && uv sync --frozen --no-dev

FROM base AS mcp

ENV PATH="/app/mcp_server/.venv/bin:$PATH" \
    CRM_MCP_HOST=0.0.0.0 \
    CRM_MCP_PORT=8765 \
    CRM_FIELD_MODULES_DIR=/app/field_modules \
    CRM_SKILL_DIST_DIR=/data/skill

WORKDIR /app/mcp_server

COPY --from=mcp-build /app/mcp_server /app/mcp_server
COPY --from=mcp-build /app/backend /app/backend
COPY field_modules /app/field_modules
COPY docs /app/docs
COPY AGENTS.md /app/AGENTS.md

RUN mkdir -p /data/skill \
    && chown -R crm:crm /app /data

USER crm

EXPOSE 8765

CMD ["crm-mcp", "serve"]

FROM node:22-alpine AS web-build

WORKDIR /app

RUN npm install -g pnpm@12.25.1

COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY frontend/ ./
RUN pnpm build

FROM nginx:1.27-alpine AS web

COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=web-build /app/dist /usr/share/nginx/html

EXPOSE 80
