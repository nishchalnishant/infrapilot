# Terraform binary from the official image, so the plan node can shell out to it.
ARG TERRAFORM_VERSION=1.17.3
FROM hashicorp/terraform:${TERRAFORM_VERSION} AS terraform

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY --from=terraform /bin/terraform /usr/local/bin/terraform

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

# Dependencies first so this layer is cached when only source code changes.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev

RUN useradd --create-home app
USER app

EXPOSE 8000
CMD ["uvicorn", "infrapilot.main:app", "--host", "0.0.0.0", "--port", "8000"]
