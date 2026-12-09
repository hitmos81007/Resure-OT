FROM python:3.12-slim

WORKDIR /app

# Pin uv version for reproducible builds
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /uvx /bin/

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY services ./services
COPY lab/plc_projects/feeder_load_mgmt/feeder_load_mgmt/pous/programs/main.st ./lab/plc_projects/feeder_load_mgmt/feeder_load_mgmt/pous/programs/main.st

ENV PORT=8000
EXPOSE 8000

CMD ["sh", "-c", "uv run --no-sync uvicorn services.api.main:app --host 0.0.0.0 --port ${PORT}"]
