# VoiceDesk AI - Setup Guide

Complete setup instructions for local development and production deployment.

## Prerequisites

- Docker & Docker Compose
- Python 3.11+
- Node.js 18+
- PostgreSQL 16 (if not using Docker)
- Redis 7 (if not using Docker)

## Local Development Setup

### 1. Clone Repository
```bash
cd aireceptionist
```

### 2. Create Environment Files

**Backend** - `backend/.env`:
```bash
cp backend/.env.example backend/.env
# Edit with your credentials
```

Required values:
- `DATABASE_URL` - PostgreSQL connection string
- `REDIS_URL` - Redis connection string
- `SECRET_KEY` - Change to secure random string
- `OPENAI_API_KEY` - Get from https://platform.openai.com
- `ELEVENLABS_API_KEY` - Get from https://elevenlabs.io
- `TWILIO_ACCOUNT_SID` - Get from https://twilio.com
- `TWILIO_AUTH_TOKEN` - Get from Twilio
- `TWILIO_PHONE_NUMBER` - Your Twilio phone number
- `STRIPE_SECRET_KEY` - Get from https://stripe.com

**Frontend** - `frontend/.env.local`:
```bash
cp frontend/.env.example frontend/.env.local
# Edit with your API URL
```

### 3. Start with Docker Compose

```bash
docker-compose up -d
```

This starts:
- PostgreSQL on port 5432
- Redis on port 6379
- Backend on port 8000
- Frontend on port 3000

### 4. Run Database Migrations

```bash
cd backend
python -m alembic upgrade head
```

### 5. Access Application

- Frontend: http://localhost:3000
- Backend API: http://localhost:8000/api
- API Docs: http://localhost:8000/api/docs

### 6. Create Test Account

Navigate to http://localhost:3000 and register a new account.

## Manual Local Setup (without Docker)

### Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -r requirements.txt

# Setup database
export DATABASE_URL=postgresql://voicedesk:password@localhost:5432/voicedesk_ai
python -m alembic upgrade head

# Run server
uvicorn app.main:app --reload --port 8000
```

### Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Run development server
npm run dev
```

## Testing

### Backend Tests

```bash
cd backend
pytest -v
pytest --cov=app tests/
```

### Frontend Tests

```bash
cd frontend
npm test
npm run test:e2e
```

## Code Quality

### Backend

```bash
cd backend

# Format code
black app/

# Lint
ruff check app/

# Type check
mypy app/
```

### Frontend

```bash
cd frontend

# Format code
npm run format

# Lint
npm run lint

# Type check
npm run type-check
```

## Development Workflow

### Adding a New Feature

1. Create feature branch: `git checkout -b feature/feature-name`
2. Implement backend API endpoint
3. Add database models if needed
4. Create migration: `alembic revision --autogenerate -m "Add feature"`
5. Implement frontend UI
6. Add tests for both backend and frontend
7. Test end-to-end
8. Create pull request

### Database Schema Changes

```bash
cd backend

# Make changes to app/models/models.py

# Create migration
alembic revision --autogenerate -m "Describe change"

# Review generated migration file

# Apply migration
alembic upgrade head
```

## Environment Variables Reference

### Backend (Required)
- `DATABASE_URL` - PostgreSQL connection string
- `REDIS_URL` - Redis URL
- `SECRET_KEY` - JWT secret key
- `OPENAI_API_KEY` - OpenAI API key
- `ELEVENLABS_API_KEY` - ElevenLabs API key
- `TWILIO_ACCOUNT_SID` - Twilio account SID
- `TWILIO_AUTH_TOKEN` - Twilio auth token
- `TWILIO_PHONE_NUMBER` - Twilio phone number

### Backend (Optional)
- `ENVIRONMENT` - development/staging/production (default: development)
- `DEBUG` - Enable debug mode (default: true in development)
- `SMTP_SERVER` - Email SMTP server (default: smtp.gmail.com)
- `SMTP_PORT` - SMTP port (default: 587)
- `SMTP_USER` - Email account
- `SMTP_PASSWORD` - Email password

### Frontend (Required)
- `NEXT_PUBLIC_API_URL` - Backend API URL

### Frontend (Optional)
- `NEXT_PUBLIC_STRIPE_KEY` - Stripe public key

## Google Sign-In Setup

Google sign-in is configured by the platform administrator in the app, not in environment variables.

1. **Backend prerequisites**: set `PUBLIC_BASE_URL` (the public URL of the API, e.g. `https://api.example.com`) and `FRONTEND_URL` (the public URL of the web app). `PROVIDER_ENCRYPTION_KEY` must be set, because the client secret is stored encrypted.
2. **Google Cloud Console**: create an OAuth 2.0 Client ID of type "Web application". Add this authorized redirect URI:
   `<PUBLIC_BASE_URL>/api/v1/auth/google/callback`
3. **Admin panel**: sign in as a platform super administrator, open Dashboard > Settings > "Google sign-in (platform administrator)", and enter the Client ID (must end in `.apps.googleusercontent.com`) and the Client secret. The secret is write-only: it is never shown again after saving.
4. **Behaviour**: once saved, the login page shows "Continue with Google". A Google account whose email is verified and which matches an existing active account signs in to that account (accounts with two-factor authentication enabled are refused and must use the password flow). A first-time Google email creates a new workspace with the user as owner.
5. **Mobile app**: the mobile app uses the same Client ID and redirect URI. After Google finishes, the backend returns to the fixed app URL `voicedesk://google-sign-in` (never taken from the request). The native registration is in place for application ID `com.apollo.aurareceiptionist`: the `voicedesk` scheme is registered on `com.linusu.flutter_web_auth_2.CallbackActivity` in `mobile/android/app/src/main/AndroidManifest.xml` and in `CFBundleURLTypes` in `mobile/ios/Runner/Info.plist`. A new platform or bundle ID needs the same registration.

## Troubleshooting

### PostgreSQL Connection Error
```
Error: could not connect to server
```
Ensure PostgreSQL is running and DATABASE_URL is correct.

### Alembic Migration Error
```
sqlalchemy.exc.ProgrammingError: database does not exist
```
Create database first:
```bash
createdb voicedesk_ai
```

### Port Already in Use
```bash
# Find and kill process using port 8000 or 3000
lsof -i :8000  # Find process
kill -9 <PID>  # Kill process
```

### Module Not Found Error
Ensure virtual environment is activated:
```bash
source venv/bin/activate
```

## Next Steps

1. Configure Twilio integration
2. Set up Stripe billing
3. Configure OpenAI and ElevenLabs
4. Create AI agents in dashboard
5. Add phone numbers
6. Test end-to-end call flow

See [DEPLOYMENT.md](DEPLOYMENT.md) for production setup.
