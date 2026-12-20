# Context War — Production Container Image (Single-Worker SQLite Profile)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CONTEXT_WAR_ENV=production \
    CONTEXT_WAR_STRICT_STARTUP=true \
    CONTEXT_WAR_DB_PATH=/app/data/context_war.db \
    CONTEXT_WAR_BACKUP_DIR=/app/data/backups \
    CONTEXT_WAR_PORT=8000

# System libraries required by RapidOCR / OpenCV / PyMuPDF
RUN apt-get update && apt-get install -y --no-install-recommends \
        libglib2.0-0 \
        libgl1 \
        libgomp1 \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Create unprivileged runtime user and persistent data directories
RUN groupadd --system appgroup \
    && useradd --system --gid appgroup --create-home --home-dir /app appuser

WORKDIR /app

# Deterministic production dependency installation
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock

# Copy application code and static assets only (persistent data excluded via .dockerignore)
COPY --chown=appuser:appgroup backend ./backend
COPY --chown=appuser:appgroup frontend ./frontend
COPY --chown=appuser:appgroup docs/benchmark_report.json ./docs/benchmark_report.json
COPY --chown=appuser:appgroup samples ./samples

# Ensure persistent volume mount target is writable by non-root user
RUN mkdir -p /app/data/library_files /app/data/backups \
    && chown -R appuser:appgroup /app/data

USER appuser

VOLUME ["/app/data"]
EXPOSE 8000

STOPSIGNAL SIGTERM

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

# Single Uvicorn worker required while SQLite is the backing database.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
