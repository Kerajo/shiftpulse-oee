FROM ghcr.io/astral-sh/uv:0.9.18 AS uv

FROM python:3.12-slim-bookworm AS dependencies
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN groupadd --gid 10001 oee && useradd --uid 10001 --gid oee --no-create-home oee
COPY --from=dependencies /app/.venv .venv
COPY oee oee
COPY alembic.ini ./
COPY alembic alembic
COPY tests tests
USER oee
EXPOSE 8000
CMD ["uvicorn", "oee.main:app", "--host", "0.0.0.0", "--port", "8000"]
