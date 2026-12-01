FROM node:22-bookworm-slim AS frontend-build
ARG BACKEND_PORT=8000
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ENV BACKEND_ORIGIN=http://127.0.0.1:${BACKEND_PORT}
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12-slim-bookworm AS backend-deps
WORKDIR /app/backend
COPY backend/requirements.lock ./requirements.lock
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --require-hashes -r requirements.lock

FROM node:22-bookworm-slim AS node-runtime

FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:/usr/local/bin:$PATH" \
    NEXT_TELEMETRY_DISABLED=1 \
    NODE_ENV=production
RUN apt-get update \
    && apt-get install -y --no-install-recommends bash ca-certificates libstdc++6 libgcc-s1 libssl3 zlib1g \
    && rm -rf /var/lib/apt/lists/*
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=backend-deps /opt/venv /opt/venv
COPY backend/ /app/backend/
COPY --from=frontend-build /app/frontend/.next/standalone/ /app/frontend/
COPY --from=frontend-build /app/frontend/.next/static/ /app/frontend/.next/static/
COPY render-start.sh /usr/local/bin/render-start
RUN chmod +x /usr/local/bin/render-start
WORKDIR /app
CMD ["/usr/local/bin/render-start"]
