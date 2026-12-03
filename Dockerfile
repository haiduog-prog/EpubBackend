# Stage 1: Build RPG React SPA (Vite -> /app/app/static/rpg)
FROM node:22-slim AS rpg-builder

WORKDIR /app/web/rpg
COPY web/rpg/package.json web/rpg/package-lock.json ./
RUN npm ci

COPY web/rpg/ ./
RUN npm run build

# Stage 2: Python FastAPI runtime (single process serving Reader + Studio + RPG)
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for lxml, ebooklib, and fast EPUB patching
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libxml2-dev \
    libxslt1-dev \
    zlib1g-dev \
    zip \
    unzip \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=rpg-builder /app/app/static/rpg /app/app/static/rpg

ENV PORT=8000
ENV RUNNING_IN_DOCKER=1
EXPOSE 8000

CMD ["sh", "-c", "python -m alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
