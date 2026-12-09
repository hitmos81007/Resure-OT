FROM python:3.12-slim

WORKDIR /app

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

COPY pyproject.toml uv.lock* ./
RUN uv sync --frozen --no-dev || uv sync --no-dev

COPY services ./services
COPY shared ./shared

ENV PORT=8000
EXPOSE 8000

CMD ["sh", "-c", "uv run uvicorn services.api.main:app --host 0.0.0.0 --port ${PORT}"]
