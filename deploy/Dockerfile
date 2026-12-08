# The demo app: FastAPI plus the graph tools. Neo4j runs in its own container (deploy/compose.yaml).
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app

# Dependencies first, so a code change does not reinstall them. The project itself is not a package.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY . .
# The app writes only build/ (pipeline.build) and runtime/ (synthetic data, conversation logs; a volume).
RUN useradd --system --uid 10001 --no-create-home --home-dir /app app \
    && mkdir -p build runtime && chown app:app build runtime
USER app

EXPOSE 8765
CMD ["sh", "deploy/start.sh"]
