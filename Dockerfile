FROM python:3.11-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HELPON_CONFIG_DIR=/app/config HELPON_DATA_DIR=/app/data
WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY config ./config
COPY scripts ./scripts

# non-root user; /app/data holds the sync state (mounted as a volume in production)
RUN useradd -m appuser && mkdir -p /app/data/processed && chown -R appuser /app/data
USER appuser

EXPOSE 8000
CMD ["uvicorn", "helpon.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
