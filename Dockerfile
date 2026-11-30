FROM python:3.11-slim AS backend

# Prevent Python from writing bytecode and buffer stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

WORKDIR /app

# Install system dependencies for spatial C-libraries, curl, and compilation
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    libgdal-dev \
    libgeos-dev \
    libproj-dev \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies with timeout and retries for network resilience
COPY requirements.txt .
RUN pip install --no-cache-dir --default-timeout=120 --retries 5 -r requirements.txt

# Copy package metadata and source files
COPY pyproject.toml .
COPY config/ config/
COPY src/ src/
COPY api/ api/
COPY scripts/ scripts/

# Install rifaccess in editable mode
RUN pip install --no-cache-dir -e .

EXPOSE 8000

# Container healthcheck using FastAPI health endpoint
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/api/v1/health || exit 1

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]

# ---- Frontend static build & Nginx runtime ----
FROM node:22-alpine AS frontend-builder

WORKDIR /repo/dashboard

# Install Node dependencies first for Docker layer caching
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci

# Copy frontend source and output/ assets synced by scripts/sync-data.mjs
COPY dashboard/ ./
COPY output/ /repo/output/

ARG NEXT_PUBLIC_ASSISTANT_API_URL=http://localhost:8001/api/v1
ENV NEXT_PUBLIC_ASSISTANT_API_URL=$NEXT_PUBLIC_ASSISTANT_API_URL
ENV NEXT_TELEMETRY_DISABLED=1

RUN npm run typecheck && npm run build

FROM nginx:alpine AS frontend

RUN sed -i 's/application\/javascript[[:space:]]*js;/application\/javascript js mjs;/' /etc/nginx/mime.types \
    && sed -i 's/application\/json[[:space:]]*json;/application\/json json geojson;/' /etc/nginx/mime.types
COPY --from=frontend-builder /repo/dashboard/out /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=5s --start-period=5s --retries=3 \
    CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
