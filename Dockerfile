# One image for both services of compose.yaml.
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.31 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-cache

COPY public_spend public_spend
COPY transform transform
# A new named volume takes the owner of the directory it is mounted on.
RUN useradd --system --uid 10001 --create-home app && install -d -o app /data

ENV PATH=/opt/venv/bin:$PATH PUBLIC_SPEND_DATA_DIR=/data PYTHONDONTWRITEBYTECODE=1
USER app
CMD ["python", "-m", "public_spend.pipeline", "daily"]
