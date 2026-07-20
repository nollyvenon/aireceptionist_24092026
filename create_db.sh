#!/bin/bash

echo "========================================="
echo "VoiceDesk AI - Database Setup Script"
echo "========================================="
echo ""

# Configuration
DB_USER="postgres"
DB_HOST="localhost"
DB_PORT="5432"
DB_NAME="voicedesk_ai"

echo "[1/4] Creating PostgreSQL database..."
psql -U $DB_USER -h $DB_HOST -c "DROP DATABASE IF EXISTS $DB_NAME;" 2>/dev/null || true
psql -U $DB_USER -h $DB_HOST -c "CREATE DATABASE $DB_NAME;"

if [ $? -eq 0 ]; then
    echo "[OK] Database '$DB_NAME' created successfully"
else
    echo "[ERROR] Failed to create database. Ensure PostgreSQL is running."
    exit 1
fi

echo ""
echo "[2/4] Installing Python dependencies..."
cd backend
pip install -q -r requirements.txt

if [ $? -eq 0 ]; then
    echo "[OK] Dependencies installed"
else
    echo "[ERROR] Failed to install dependencies"
    exit 1
fi

echo ""
echo "[3/4] Running database migrations..."
export DATABASE_URL="postgresql://$DB_USER:postgres@$DB_HOST:$DB_PORT/$DB_NAME"
python -m alembic upgrade head

if [ $? -eq 0 ]; then
    echo "[OK] Migrations completed successfully"
else
    echo "[ERROR] Migration failed"
    exit 1
fi

echo ""
echo "[4/4] Verifying database..."
psql -U $DB_USER -h $DB_HOST -d $DB_NAME -c "\dt" | head -5

echo ""
echo "========================================="
echo "Database setup complete!"
echo "========================================="
echo ""
echo "Environment file content:"
echo "DATABASE_URL=postgresql://$DB_USER:postgres@$DB_HOST:$DB_PORT/$DB_NAME"
echo ""
echo "To start the backend:"
echo "cd backend"
echo "python -m uvicorn app.main:app --reload"
echo ""
