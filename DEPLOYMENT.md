# VoiceDesk AI - Deployment Guide

Production deployment instructions for AWS, Heroku, Azure, and other platforms.

## Pre-Deployment Checklist

- [ ] Database configured and migrated
- [ ] Environment variables set for production
- [ ] TLS/SSL certificates configured
- [ ] API keys validated (OpenAI, Twilio, ElevenLabs, Stripe)
- [ ] Email service configured (SMTP or SendGrid)
- [ ] Monitoring setup (Sentry, DataDog)
- [ ] Backups configured
- [ ] Security audit completed
- [ ] Rate limiting configured
- [ ] CORS settings finalized
- [ ] Google sign-in (optional): `PUBLIC_BASE_URL` and `FRONTEND_URL` set to the production URLs, the redirect URI `<PUBLIC_BASE_URL>/api/v1/auth/google/callback` registered in Google Cloud Console, and the Client ID and secret saved in the admin panel (see SETUP.md, "Google Sign-In Setup")
- [x] Mobile Google sign-in: the `voicedesk://google-sign-in` return scheme is registered in the Android and iOS projects for `com.apollo.aurareceiptionist` (see SETUP.md, "Google Sign-In Setup", step 5)

## AWS Deployment (EC2 + RDS + ElastiCache)

### 1. Create Infrastructure

```bash
# Create RDS PostgreSQL instance
aws rds create-db-instance \
  --db-instance-identifier voicedesk-db \
  --db-instance-class db.t3.small \
  --engine postgres \
  --master-username voicedesk \
  --master-user-password <strong-password> \
  --allocated-storage 50

# Create ElastiCache Redis
aws elasticache create-cache-cluster \
  --cache-cluster-id voicedesk-redis \
  --cache-node-type cache.t3.micro \
  --engine redis

# Create EC2 instance (Ubuntu 22.04)
aws ec2 run-instances \
  --image-id ami-0c55b159cbfafe1f0 \
  --instance-type t3.medium \
  --key-name voicedesk-key
```

### 2. Deploy Application

```bash
# SSH into EC2 instance
ssh -i voicedesk-key.pem ec2-user@<instance-ip>

# Install dependencies
sudo apt update
sudo apt install -y python3.11 python3.11-venv nodejs npm postgresql-client

# Clone repository
git clone <repo-url>
cd aireceptionist

# Backend setup
cd backend
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run migrations
export DATABASE_URL=postgresql://...
alembic upgrade head

# Start backend with Gunicorn
gunicorn -w 4 -b 0.0.0.0:8000 app.main:app

# Frontend setup (in new terminal)
cd ../frontend
npm ci
npm run build
npm run start
```

### 3. Configure Nginx Reverse Proxy

```bash
sudo apt install nginx

sudo tee /etc/nginx/sites-available/voicedesk > /dev/null <<EOF
upstream backend {
    server localhost:8000;
}

upstream frontend {
    server localhost:3000;
}

server {
    listen 80;
    server_name yourdomain.com;

    # Redirect to HTTPS
    return 301 https://\$server_name\$request_uri;
}

server {
    listen 443 ssl http2;
    server_name yourdomain.com;

    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;

    # API routes
    location /api {
        proxy_pass http://backend;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }

    # Frontend
    location / {
        proxy_pass http://frontend;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
    }
}
EOF

sudo systemctl restart nginx
```

## Heroku Deployment

### 1. Prepare for Deployment

```bash
# Create Procfile
echo "web: gunicorn -w 4 app.main:app" > Procfile

# Create runtime.txt
echo "python-3.11.0" > runtime.txt
```

### 2. Deploy Backend

```bash
# Install Heroku CLI
npm install -g heroku

# Login to Heroku
heroku login

# Create app
heroku create voicedesk-api

# Add PostgreSQL addon
heroku addons:create heroku-postgresql:standard-0 -a voicedesk-api

# Add Redis addon
heroku addons:create heroku-redis:premium-0 -a voicedesk-api

# Set environment variables
heroku config:set SECRET_KEY=<secure-key> -a voicedesk-api
heroku config:set OPENAI_API_KEY=<key> -a voicedesk-api
heroku config:set ELEVENLABS_API_KEY=<key> -a voicedesk-api
heroku config:set TWILIO_ACCOUNT_SID=<sid> -a voicedesk-api
heroku config:set TWILIO_AUTH_TOKEN=<token> -a voicedesk-api
heroku config:set TWILIO_PHONE_NUMBER=<number> -a voicedesk-api

# Deploy
git push heroku main

# Run migrations
heroku run "alembic upgrade head" -a voicedesk-api
```

### 3. Deploy Frontend (Vercel)

```bash
cd frontend
npm install -g vercel
vercel

# Set environment variables in Vercel dashboard
NEXT_PUBLIC_API_URL=https://voicedesk-api.herokuapp.com/api
```

## Docker Kubernetes Deployment

### 1. Create Docker Images

```bash
# Build backend image
docker build -t voicedesk-backend:latest ./backend

# Build frontend image
docker build -t voicedesk-frontend:latest ./frontend

# Tag for registry
docker tag voicedesk-backend:latest <registry>/voicedesk-backend:latest
docker tag voicedesk-frontend:latest <registry>/voicedesk-frontend:latest

# Push to registry
docker push <registry>/voicedesk-backend:latest
docker push <registry>/voicedesk-frontend:latest
```

### 2. Create Kubernetes Manifests

See `k8s/` directory for complete manifests:
- Deployments
- Services
- ConfigMaps
- Secrets
- Ingress

### 3. Deploy to Kubernetes

```bash
kubectl create namespace voicedesk
kubectl apply -f k8s/ -n voicedesk
```

## Monitoring & Logging

### Set Up Sentry

```python
# In backend/app/main.py
import sentry_sdk

sentry_sdk.init(
    dsn="<sentry-dsn>",
    traces_sample_rate=1.0,
    environment="production"
)
```

### Set Up CloudWatch / DataDog

Configure logging and metrics collection for:
- Application errors
- Performance metrics
- Database query times
- API response times
- Call durations

## Backup & Disaster Recovery

### Database Backups

```bash
# Automated daily backups
aws rds create-db-snapshot \
  --db-instance-identifier voicedesk-db \
  --db-snapshot-identifier voicedesk-db-$(date +%Y%m%d)
```

### Restore from Backup

```bash
aws rds restore-db-instance-from-db-snapshot \
  --db-instance-identifier voicedesk-db-restored \
  --db-snapshot-identifier voicedesk-db-20240115
```

## Scaling

### Horizontal Scaling (Add More Servers)

```bash
# Add load balancer
aws elbv2 create-load-balancer \
  --name voicedesk-lb \
  --subnets subnet-1 subnet-2

# Add auto-scaling group
aws autoscaling create-auto-scaling-group \
  --auto-scaling-group-name voicedesk-asg \
  --min-size 2 \
  --max-size 10 \
  --desired-capacity 3
```

### Vertical Scaling (Larger Instance)

```bash
# Update instance type
aws ec2 modify-instance-attribute \
  --instance-id i-1234567890abcdef0 \
  --instance-type t3.large
```

## Maintenance

### Database Maintenance Window

```bash
# Scheduled maintenance (usually during low-traffic times)
aws rds modify-db-instance \
  --db-instance-identifier voicedesk-db \
  --preferred-maintenance-window sun:03:00-sun:04:00
```

### Zero-Downtime Deployments

```bash
# Rolling update
kubectl set image deployment/backend \
  backend=<registry>/voicedesk-backend:v2 \
  -n voicedesk \
  --record

# Monitor rollout
kubectl rollout status deployment/backend -n voicedesk
```

## Troubleshooting

### High Memory Usage
- Increase instance size
- Optimize database queries
- Configure connection pooling

### Slow API Responses
- Enable caching (Redis)
- Add database indexes
- Optimize N+1 queries

### Database Connection Errors
- Increase max connections
- Enable connection pooling
- Monitor active connections

## Support & Additional Resources

- API Documentation: `/api/docs`
- Logs: CloudWatch / Application logs
- Monitoring: Sentry / DataDog dashboards
- Support: support@voicedesk.ai

See [SETUP.md](SETUP.md) for development setup.
