# ─────────────────────────────────────────────────────────────
# Stage 1 — Build React SPA
# ─────────────────────────────────────────────────────────────
FROM node:20-slim AS web-builder

WORKDIR /build/web

# Install deps first (layer-cached unless package*.json changes)
COPY web/package.json web/package-lock.json ./
RUN npm ci --prefer-offline

# Copy source and build
COPY web/ ./
# Inject public vars at build time (non-secret, safe to bake in)
ARG VITE_SUPABASE_URL
ARG VITE_SUPABASE_ANON_KEY
ARG VITE_API_URL=/api
ARG VITE_TURNSTILE_SITE_KEY
ENV VITE_SUPABASE_URL=$VITE_SUPABASE_URL \
    VITE_SUPABASE_ANON_KEY=$VITE_SUPABASE_ANON_KEY \
    VITE_API_URL=$VITE_API_URL \
    VITE_TURNSTILE_SITE_KEY=$VITE_TURNSTILE_SITE_KEY

RUN npm run build
# Output: /build/web/dist

# ─────────────────────────────────────────────────────────────
# Stage 2 — Python API runtime
# ─────────────────────────────────────────────────────────────
FROM python:3.11-slim AS api

# System deps: psycopg2 needs libpq; pdfplumber needs pdfminer deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    libgcc-s1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps (backend-only subset — no Streamlit/Plotly; see
# requirements-prod.txt), pinned to the same known-good versions as CI via
# constraints.txt. Layer-cached unless either file changes.
COPY requirements-prod.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements-prod.txt -c constraints.txt

# Copy application code
COPY api/        ./api/
COPY core/       ./core/
COPY pipeline/   ./pipeline/
COPY database/   ./database/
COPY storage/    ./storage/
COPY config/     ./config/
# The API still imports two non-UI modules from the legacy Streamlit package
# (Supabase client + goals manager). Ship just those so the Streamlit UI stays
# out of the image. TODO: relocate these out of dashboard/ and drop this.
COPY dashboard/supabase_client.py dashboard/goals_manager.py ./dashboard/

# Copy React build output from Stage 1
COPY --from=web-builder /build/web/dist ./web/dist

# Data dir — Bronze/Silver/Gold stay here at runtime.
# In prod, mount a persistent volume or rely on Azure Blob only.
RUN mkdir -p data/bronze data/silver data/gold data/manual data/goals

# Non-root user for security
RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app
USER appuser

# This image is the prod-serving artifact: it bakes in web/dist and serves the
# API under /api + the SPA at /. RUN_MODE=prod switches api.main into that mode
# (see api/main.py). Dev runs uvicorn directly, not this image.
ENV RUN_MODE=prod

# Uvicorn port (Azure App Service expects 8000 or $PORT)
ENV PORT=8000
EXPOSE 8000

# Entrypoint: apply DB schema migrations (idempotent) then start the server.
# NOTE: this is the schema runner (database/migrations/*.sql), NOT the one-shot
# flat-file→Postgres ETL in the repo-root migrate.py.
CMD ["sh", "-c", \
     "python -m database.migrate && \
      uvicorn api.main:app \
        --host 0.0.0.0 \
        --port ${PORT} \
        --proxy-headers \
        --forwarded-allow-ips='*'"]
