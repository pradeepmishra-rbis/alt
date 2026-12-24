# One image for every backend process; the command decides which one runs.
FROM python:3.12-slim AS build
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
# The optional ca secret lets the build run behind a proxy that re-signs TLS.
RUN --mount=type=secret,id=ca \
    if [ -s /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca PIP_CERT=/run/secrets/ca; fi; \
    pip install --no-cache-dir --disable-pip-version-check uv==0.11.32 \
    && uv sync --frozen --no-dev --extra hosted-llm --no-install-project
COPY src src
COPY alembic alembic
COPY alembic.ini ./
RUN --mount=type=secret,id=ca \
    if [ -s /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca; fi; \
    uv sync --frozen --no-dev --extra hosted-llm

FROM python:3.12-slim
RUN useradd --uid 10001 --create-home aitp && mkdir -p /app/var/sftp/inbound && chown -R aitp /app/var
WORKDIR /app
COPY --from=build /app /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER aitp
EXPOSE 8000
CMD ["uvicorn", "aitp.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
