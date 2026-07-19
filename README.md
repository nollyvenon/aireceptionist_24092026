# VoiceDesk AI — Enterprise AI Voice Receptionist SaaS

A production-ready SaaS platform where businesses purchase an AI Receptionist that answers phone calls exactly like a human receptionist.

## Features

### Core Voice & Phone
- **Inbound Call Handling** — AI answers calls 24/7
- **Natural Conversation** — Speech-to-text, LLM processing, text-to-speech
- **Call Recording & Transcription** — Complete call history with automatic transcripts
- **Call Transfer & Escalation** — Route to humans when needed
- **Multi-Phone Numbers** — Support unlimited phone numbers per tenant

### AI Capabilities
- **FAQ Answering** — Answer from knowledge base automatically
- **Appointment Booking** — Schedule appointments across calendars
- **Lead Qualification** — Score and route leads intelligently
- **Customer Data Collection** — Capture contact info and requirements
- **CRM Integration** — Auto-update contacts and deals
- **Sentiment Analysis** — Detect customer emotion during calls
- **Call Summarization** — Generate automatic call summaries

### Business Features
- **CRM** — Contacts, companies, deals, pipelines, activities
- **Appointments** — Google/Outlook/Apple Calendar integration
- **Knowledge Base** — PDF, DOCX, website, Notion upload with RAG
- **Automations** — Visual workflow builder with triggers & actions
- **SMS & Email** — Twilio/SendGrid integration with templates
- **Analytics** — Real-time dashboards, reports, metrics
- **Billing** — Stripe subscriptions with usage-based pricing

### Multi-Tenant SaaS
- **Complete Tenant Isolation** — No cross-tenant data access
- **RBAC** — Super Admin, Owner, Manager, Receptionist, Sales, Support, Viewer roles
- **Custom Roles** — Define granular permissions
- **Audit Logs** — Track all actions for compliance

## Tech Stack

### Frontend
- **Next.js 14** — React framework with App Router
- **TypeScript** — Type safety
- **Tailwind CSS** — Utility-first styling
- **Shadcn UI** — Accessible component library
- **Zustand** — State management
- **TanStack Query** — Server state management
- **React Hook Form** — Form handling

### Backend
- **FastAPI** — Modern Python web framework
- **SQLAlchemy** — ORM with async support
- **Pydantic** — Data validation
- **Alembic** — Database migrations
- **Celery** — Async task queue
- **Redis** — Caching & session store

### AI & Voice
- **OpenAI GPT-4** — Conversation understanding & generation
- **OpenAI Whisper** — Speech-to-text
- **ElevenLabs** — Natural text-to-speech
- **OpenAI Realtime API** — Low-latency voice conversations
- **Pinecone/pgvector** — Vector embeddings for RAG
- **Twilio** — Phone provider integration

### Database
- **PostgreSQL 16** — Primary database
- **pgvector** — Vector storage for embeddings
- **Redis** — Cache & session storage

### Deployment
- **Docker** — Containerization
- **Kubernetes** — Orchestration
- **GitHub Actions** — CI/CD
- **AWS** — Cloud infrastructure

## Quick Start

### Prerequisites
- Docker & Docker Compose
- Python 3.11+
- Node.js 18+
- PostgreSQL 16
- Redis 7

### Development Setup

```bash
# Clone & setup
git clone <repo>
cd aireceptionist

# Start all services
docker-compose up -d

# Backend setup
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python -m pytest

# Frontend setup
cd ../frontend
npm install
npm run dev

# Visit http://localhost:3000
```

### Environment Variables

Create `.env.local` in each directory:

**Backend** (`.env`):
```
DATABASE_URL=postgresql://voicedesk:password@localhost:5432/voicedesk_ai
REDIS_URL=redis://localhost:6379
OPENAI_API_KEY=sk-...
ELEVENLABS_API_KEY=...
TWILIO_ACCOUNT_SID=...
TWILIO_AUTH_TOKEN=...
STRIPE_SECRET_KEY=sk_test_...
```

**Frontend** (`.env.local`):
```
NEXT_PUBLIC_API_URL=http://localhost:8000/api
NEXT_PUBLIC_STRIPE_KEY=pk_test_...
```

## Project Structure

```
aireceptionist/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI entry point
│   │   ├── config.py               # Configuration
│   │   ├── models/                 # SQLAlchemy models
│   │   ├── schemas/                # Pydantic schemas
│   │   ├── api/                    # API routes
│   │   ├── services/               # Business logic
│   │   ├── security/               # Auth & security
│   │   └── tasks/                  # Celery tasks
│   ├── migrations/                 # Alembic migrations
│   ├── tests/                      # Test suite
│   ├── requirements.txt            # Python dependencies
│   └── Dockerfile                  # Docker image
│
├── frontend/
│   ├── src/
│   │   ├── app/                    # Next.js App Router
│   │   ├── components/             # React components
│   │   ├── features/               # Feature modules
│   │   ├── lib/                    # Utilities & helpers
│   │   ├── hooks/                  # Custom hooks
│   │   ├── types/                  # TypeScript types
│   │   └── styles/                 # Global styles
│   ├── public/                     # Static assets
│   ├── package.json
│   └── Dockerfile.dev              # Development Docker image
│
├── docker-compose.yml              # Local development stack
└── README.md
```

## API Documentation

### Authentication
- `POST /api/v1/auth/register` — Register new account
- `POST /api/v1/auth/login` — Login with email/password
- `POST /api/v1/auth/login/google` — OAuth login
- `POST /api/v1/auth/2fa/setup` — Setup 2FA
- `POST /api/v1/auth/2fa/verify` — Verify 2FA code

### Phone & Calls
- `GET /api/v1/calls` — List calls
- `POST /api/v1/calls/{id}/transfer` — Transfer call
- `POST /api/v1/calls/{id}/record` — Start/stop recording
- `GET /api/v1/calls/{id}/transcript` — Get transcript

### CRM
- `GET /api/v1/contacts` — List contacts
- `POST /api/v1/contacts` — Create contact
- `GET /api/v1/contacts/{id}` — Get contact
- `PUT /api/v1/contacts/{id}` — Update contact

### Appointments
- `GET /api/v1/appointments` — List appointments
- `POST /api/v1/appointments` — Create appointment
- `PUT /api/v1/appointments/{id}` — Update appointment
- `DELETE /api/v1/appointments/{id}` — Cancel appointment

Full OpenAPI docs available at `/api/docs`

## Testing

```bash
# Backend tests
cd backend
pytest -v
pytest --cov=app tests/

# Frontend tests
cd frontend
npm run test
npm run test:e2e
```

## Deployment

### Production Checklist
- [ ] Environment variables configured
- [ ] Database migrations run
- [ ] TLS/SSL certificates configured
- [ ] AI provider keys set (OpenAI, ElevenLabs)
- [ ] Twilio credentials configured
- [ ] Stripe keys configured
- [ ] Email provider configured (SendGrid)
- [ ] Monitoring setup (Sentry, Datadog)
- [ ] Backups configured
- [ ] Security audit completed

### Kubernetes Deployment

```bash
# Apply manifests
kubectl apply -f k8s/

# Check status
kubectl get pods -n voicedesk

# View logs
kubectl logs -f deployment/backend -n voicedesk
```

## Documentation

- [Architecture](docs/architecture.md)
- [Database Schema](docs/database.md)
- [API Reference](docs/api.md)
- [Security](docs/security.md)
- [Deployment Guide](docs/deployment.md)
- [Contributing Guidelines](CONTRIBUTING.md)

## License

Proprietary — VoiceDesk AI, All Rights Reserved

## Support

- Documentation: https://docs.voicedesk.ai
- Email: support@voicedesk.ai
- Discord: https://discord.gg/voicedesk
