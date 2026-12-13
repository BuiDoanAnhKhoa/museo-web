FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    DATASET_DIR=/app/Dataset \
    DATABASE_URL=sqlite:////app/backend/museum.db

WORKDIR /app

# Install backend dependencies
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r ./backend/requirements.txt \
    && useradd -m -u 1000 user

# Copy application, web frontend, and optimized museum dataset
COPY --chown=user:user backend ./backend
COPY --chown=user:user web ./web
COPY --chown=user:user Dataset ./Dataset
COPY --chown=user:user entrypoint.sh ./entrypoint.sh
RUN chmod +x ./entrypoint.sh

# Pre-build SQLite database during image build for fast cold starts
USER user
WORKDIR /app/backend
RUN alembic upgrade head && python -m scripts.import_dataset

EXPOSE 7860
CMD ["/app/entrypoint.sh"]
