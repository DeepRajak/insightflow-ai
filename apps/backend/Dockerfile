FROM python:3.12-slim

WORKDIR /app

# System deps:
#  - libpango/cairo   → WeasyPrint (HTML → PDF)
#  - fonts-dejavu     → signs the report fonts lack, such as the rupee
#  - build-essential  → native extensions (asyncpg, psycopg)
#  - curl             → health checks
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0 \
    libcairo2 libgdk-pixbuf-2.0-0 libffi-dev shared-mime-info \
    fonts-dejavu-core \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Python deps first (layer-cached unless requirements.txt changes)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# App source
COPY . .

# Fewer threads and memory arenas: each one keeps memory that a 512 MB server cannot spare.
ENV POLARS_MAX_THREADS=2 MALLOC_ARENA_MAX=2

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
  CMD curl -f http://localhost:8000/health/live || exit 1

# One worker, and keep it at one: running loads, rate limits and the clean-up at start-up live in
# this process. It also fits 512 MB together with the loaded datasets.
CMD ["gunicorn", "app.main:app", \
     "-k", "uvicorn.workers.UvicornWorker", \
     "--bind", "0.0.0.0:8000", \
     "--timeout", "120", \
     "--graceful-timeout", "30"]
