FROM python:3.12-slim

WORKDIR /app

# System deps:
#  - libmagic1        → python-magic (file magic-byte sniff)
#  - libpango/cairo   → WeasyPrint (HTML → PDF)
#  - build-essential  → native extensions (asyncpg, psycopg)
#  - curl             → health checks
RUN apt-get update && apt-get install -y --no-install-recommends \
    libmagic1 \
    libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0 \
    libcairo2 libgdk-pixbuf-2.0-0 libffi-dev shared-mime-info \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Python deps first (layer-cached unless requirements.txt changes)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# App source
COPY . .

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

# 2 workers — Render free tier has 512 MB RAM; each gunicorn+uvicorn worker ~150 MB
CMD ["gunicorn", "app.main:app", \
     "-w", "2", \
     "-k", "uvicorn.workers.UvicornWorker", \
     "--bind", "0.0.0.0:8000", \
     "--timeout", "120", \
     "--graceful-timeout", "30"]
