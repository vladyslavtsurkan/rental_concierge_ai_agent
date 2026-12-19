# App image. Not used by compose in Phase 0; needed later for the Agent Server (Phase 6).
FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.8.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# deps first (cache layer), then the project
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY README.md ./
RUN uv sync --frozen --no-dev

RUN useradd --system --create-home app
USER app
ENV PATH="/app/.venv/bin:$PATH"
ENTRYPOINT ["concierge"]
