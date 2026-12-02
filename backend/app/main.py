from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
import logging

from sqlalchemy import text

from app.api.v1 import router as api_v1_router
from app.config import settings
from app.database import async_engine

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting VoiceDesk AI...")
    engine = app.state.engine
    try:
        # The schema is managed by Alembic. The container start command runs
        # `alembic upgrade head` before the server starts.
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        logger.info("Database connected successfully")
    except Exception as e:
        logger.warning("Database connection check failed at startup: %s", e)
    logger.info("VoiceDesk AI started successfully")
    yield
    # Shutdown: close pooled connections while the loop that opened them is still running.
    await engine.dispose()
    logger.info("Shutting down VoiceDesk AI...")


# Create FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Enterprise AI Voice Receptionist SaaS Platform",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

# The engine the lifespan checks and disposes. Tests substitute a non-pooling engine so
# that no connection outlives the event loop TestClient creates for each lifespan.
app.state.engine = async_engine

# Middleware: CORS. Origins come only from settings; a wildcard is rejected at config load.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Middleware: Trusted Hosts. Always enforced, in every environment.
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=settings.ALLOWED_HOSTS,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Headers that stop browsers from sniffing, framing or caching API responses."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.ENVIRONMENT == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith("/api/v1/auth") or request.url.path.startswith("/api/v1/telephony"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log the full error server-side. Clients receive a generic message only."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# Health check
@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
    }


@app.get("/")
async def root():
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/api/docs",
        "api": "/api/v1",
    }


# API Routes
app.include_router(api_v1_router)


if __name__ == "__main__":  # pragma: no cover - development entry point, run via uvicorn
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
        log_level="info",
    )
