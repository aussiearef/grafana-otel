# syntax=docker/dockerfile:1

# 1. Compile the website. The output is platform-independent, so it is always built natively.
FROM --platform=$BUILDPLATFORM node:24-alpine AS website
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2. Install the hash-pinned Python dependencies.
FROM python:3.13-slim AS python-base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

# Optional: `docker build --target test .` runs the backend tests. Not part of the final image.
FROM python-base AS test
COPY backend/requirements-dev.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements-dev.txt
COPY backend/ ./
RUN python -m pytest -q -p no:cacheprovider

# 3. The image that students run: one process, one port, no API key.
FROM python-base AS runtime
COPY backend/app ./app
COPY --from=website /build/dist ./static
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin lab
USER 10001

# The OTLP endpoint is deliberately not set here: it belongs to the deployment.
ENV OTEL_SERVICE_NAME=ai-observability \
    OTEL_EXPORTER_OTLP_PROTOCOL=grpc \
    OTEL_METRIC_EXPORT_INTERVAL=15000

EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8080/api/health', timeout=2)"]

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", \
     "--no-access-log", "--no-server-header", "--timeout-graceful-shutdown", "5"]
