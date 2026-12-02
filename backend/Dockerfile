FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    curl \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create upload directory
RUN mkdir -p uploads

# Make the application package importable from every entry point. Alembic loads
# migrations/env.py, which imports app.*, and does not put the working directory on
# sys.path by itself. PYTHONUNBUFFERED keeps container logs live.
ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1

# Apply database migrations, then start the server. A failed migration stops the
# container instead of serving requests against an out-of-date schema.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
