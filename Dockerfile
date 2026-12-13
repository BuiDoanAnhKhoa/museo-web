FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    DATASET_DIR=/app/Dataset \
    DATABASE_URL=sqlite:////app/data/museum.db

WORKDIR /app

# Create non-root user and writable directories first
RUN useradd -m -u 1000 user \
    && mkdir -p /app/data /app/backend /app/web /app/Dataset \
    && chown -R user:user /app

# Install backend dependencies without creating root-owned folders under /app
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt

# Copy application, web frontend, and optimized museum dataset
COPY --chown=user:user backend ./backend
COPY --chown=user:user web ./web
COPY --chown=user:user Dataset ./Dataset
COPY --chown=user:user entrypoint.sh ./entrypoint.sh
RUN chmod +x ./entrypoint.sh \
    && chown -R user:user /app

# Pre-build SQLite database during image build for fast cold starts
USER user
WORKDIR /app/backend
RUN alembic upgrade head && python -m scripts.import_dataset

EXPOSE 7860
CMD ["/app/entrypoint.sh"]
