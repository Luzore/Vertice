# VERTICE backend image. Build context: the repository root (see docker-compose.yml).

# The dashboard is built once here and served by the API as static files.
FROM node:22-slim AS dashboard
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Claude Code, the AI analyst the system calls with `claude -p` (ROADMAP section 9).
# Only its native program is kept. The version is pinned: it changes when this line
# changes, never by itself.
FROM node:22-slim AS claude
ARG CLAUDE_CODE_VERSION=2.1.332
RUN npm install -g --no-audit --no-fund "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
    && cp "$(npm root -g)/@anthropic-ai/claude-code/bin/claude.exe" /claude \
    && /claude --version

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

RUN pip install --no-cache-dir uv==0.11.32

# Dependencies first, so editing code does not reinstall them.
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-dev

COPY --from=claude /claude /usr/local/bin/claude
# No self-updates, telemetry or error reports from inside the server.
ENV DISABLE_AUTOUPDATER=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1

COPY backend/ ./
COPY config/ /app/config/
COPY prompts/ /app/prompts/
COPY schemas/ /app/schemas/
COPY --from=dashboard /build/dist /app/frontend/dist

# Run as an unprivileged user. The database lives in /app/data and Claude Code's login
# in /home/vertice: both are volumes, so they outlive a rebuilt image.
RUN useradd --create-home --uid 1000 vertice \
    && mkdir -p /app/data /app/runs \
    && chown -R vertice:vertice /app/data /app/runs /home/vertice
USER vertice

ENV DATABASE_URL=sqlite:////app/data/vertice.db
EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
