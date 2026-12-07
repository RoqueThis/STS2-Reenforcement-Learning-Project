FROM python:3.11-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash vscode

ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /opt/rl-project
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache \
    && uv pip check --python /opt/venv/bin/python \
    && chown -R vscode:vscode /opt/venv

USER vscode
