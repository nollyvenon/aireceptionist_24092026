#!/usr/bin/env pwsh

Write-Host "=========================================" -ForegroundColor Green
Write-Host "VoiceDesk AI - Database Setup Script" -ForegroundColor Green
Write-Host "=========================================" -ForegroundColor Green
Write-Host ""

# Configuration
$dbUser = "postgres"
$dbHost = "localhost"
$dbPort = "5432"
$dbName = "voicedesk_ai"
$dbPassword = "postgres"

Write-Host "[1/4] Creating PostgreSQL database..." -ForegroundColor Cyan

# Check if psql is available
$psqlPath = "C:\Program Files\PostgreSQL\18\bin\psql.exe"
if (-not (Test-Path $psqlPath)) {
    $psqlPath = "psql"  # Try system PATH
}

# Drop existing database if it exists
Write-Host "Checking for existing database..." -ForegroundColor Gray
& $psqlPath -U $dbUser -h $dbHost -c "DROP DATABASE IF EXISTS $dbName;" 2>&1 | Out-Null

# Create database
$createResult = & $psqlPath -U $dbUser -h $dbHost -c "CREATE DATABASE $dbName;" 2>&1

if ($LASTEXITCODE -eq 0) {
    Write-Host "[OK] Database '$dbName' created successfully" -ForegroundColor Green
} else {
    Write-Host "[ERROR] Failed to create database. Ensure PostgreSQL is running." -ForegroundColor Red
    Write-Host "Error details: $createResult" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "[2/4] Installing Python dependencies..." -ForegroundColor Cyan

Set-Location backend
$pipResult = pip install -q -r requirements.txt 2>&1

if ($LASTEXITCODE -eq 0) {
    Write-Host "[OK] Dependencies installed" -ForegroundColor Green
} else {
    Write-Host "[ERROR] Failed to install dependencies" -ForegroundColor Red
    Write-Host "Error details: $pipResult" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "[3/4] Running database migrations..." -ForegroundColor Cyan

$env:DATABASE_URL = "postgresql://${dbUser}:${dbPassword}@${dbHost}:${dbPort}/${dbName}"

$migrationResult = python -m alembic upgrade head 2>&1

if ($LASTEXITCODE -eq 0) {
    Write-Host "[OK] Migrations completed successfully" -ForegroundColor Green
} else {
    Write-Host "[ERROR] Migration failed" -ForegroundColor Red
    Write-Host "Error details: $migrationResult" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "[4/4] Verifying database..." -ForegroundColor Cyan

$tables = & $psqlPath -U $dbUser -h $dbHost -d $dbName -c "\dt" 2>&1
Write-Host $tables | Select-Object -First 10 -ForegroundColor Gray

Write-Host ""
Write-Host "=========================================" -ForegroundColor Green
Write-Host "Database setup complete!" -ForegroundColor Green
Write-Host "=========================================" -ForegroundColor Green
Write-Host ""

Write-Host "Environment configuration:" -ForegroundColor Yellow
Write-Host "DATABASE_URL=postgresql://${dbUser}:${dbPassword}@${dbHost}:${dbPort}/${dbName}" -ForegroundColor Yellow
Write-Host ""

Write-Host "To start the backend:" -ForegroundColor Yellow
Write-Host "cd backend" -ForegroundColor Gray
Write-Host "python -m uvicorn app.main:app --reload" -ForegroundColor Gray
Write-Host ""
