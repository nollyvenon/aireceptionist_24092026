"""Marketplace and integration routes"""

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from app.models.integration import Integration, APIKey, Webhook
from app.middleware.auth import get_current_user
from app.models.user import User
from app.services.integration_catalog import CATALOG, CatalogEntry, get_entry
from app.services.integration_connectivity import CONNECTION_TESTS, ConnectionCheckError
from app.services.secret_box import (
    SecretBoxNotConfiguredError,
    SecretDecryptionError,
    decrypt_secret,
    encrypt_secret,
    mask_secret,
)

router = APIRouter(prefix="/api/v1/marketplace", tags=["marketplace"])


def _catalog_view(entry: CatalogEntry, installed: bool) -> Dict[str, Any]:
    return {
        "name": entry["name"],
        "label": entry["label"],
        "category": entry["category"],
        "status": entry["status"],
        "required_fields": entry["required_fields"],
        "optional_fields": entry["optional_fields"],
        "connection_test": entry["connection_test"],
        "installed": installed,
    }


def _active_install(db: Session, org_id: UUID, name: str) -> Optional[Integration]:
    return db.query(Integration).filter(
        Integration.organization_id == org_id,
        Integration.name == name,
        Integration.is_active.is_(True),
    ).first()


def _get_integration(db: Session, user: User, integration_id: UUID) -> Integration:
    integration = db.query(Integration).filter(
        Integration.id == integration_id,
        Integration.organization_id == user.organization_id,
    ).first()
    if integration is None:
        raise HTTPException(status_code=404, detail="Integration not found")
    return integration


def _split_config(config: Dict[str, Any], entry: Optional[CatalogEntry], updates: Dict[str, Any]) -> Dict[str, Any]:
    """Store secret fields encrypted and everything else in plain settings."""
    settings_map: Dict[str, Any] = dict(config.get("settings", {}))
    secrets_map: Dict[str, str] = dict(config.get("secrets", {}))
    secret_names = set(entry["secret_fields"]) if entry else set()
    for key, value in updates.items():
        if key in secret_names:
            if value in (None, ""):
                secrets_map.pop(key, None)
            else:
                secrets_map[key] = encrypt_secret(str(value))
        else:
            if value is None:
                settings_map.pop(key, None)
            else:
                settings_map[key] = value
    return {"settings": settings_map, "secrets": secrets_map}


def _masked_config(integration: Integration) -> Dict[str, Any]:
    config = integration.config or {}
    masked: Dict[str, Any] = {}
    for key, token in (config.get("secrets") or {}).items():
        try:
            masked[key] = mask_secret(decrypt_secret(token))
        except SecretDecryptionError:
            masked[key] = "****"
    return {"settings": dict(config.get("settings") or {}), "secrets": masked}


def _integration_view(integration: Integration) -> Dict[str, Any]:
    entry = get_entry(integration.name)
    return {
        "id": str(integration.id),
        "name": integration.name,
        "label": entry["label"] if entry else integration.name,
        "category": integration.category or (entry["category"] if entry else None),
        "is_active": integration.is_active,
        "installed_at": integration.installed_at.isoformat() if integration.installed_at else None,
        "config": _masked_config(integration),
    }


# List available integrations (public catalog)
@router.get("/integrations")
async def list_integrations():
    """List available integrations"""
    return {
        "integrations": [
            {
                "name": e["name"],
                "label": e["label"],
                "status": e["status"],
                "category": e["category"],
                "required_fields": e["required_fields"],
                "connection_test": e["connection_test"],
            }
            for e in CATALOG.values()
        ]
    }


# Integration detail, with the organization's install state
@router.get("/integrations/{integration_name}")
async def get_integration_details(
    integration_name: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get one catalog integration and whether this organization has it installed"""
    entry = get_entry(integration_name)
    if entry is None:
        raise HTTPException(status_code=404, detail="Integration not found")
    installed = _active_install(db, current_user.organization_id, integration_name) is not None
    return _catalog_view(entry, installed)


# Install integration
@router.post("/integrations/{integration_name}/install")
async def install_integration(
    integration_name: str,
    config: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Install a catalog integration for the organization. Secrets are encrypted at rest."""
    entry = get_entry(integration_name)
    if entry is None:
        raise HTTPException(status_code=404, detail="Integration not found")
    missing = [f for f in entry["required_fields"] if config.get(f) in (None, "")]
    if missing:
        raise HTTPException(status_code=422, detail=f"Missing required fields: {', '.join(missing)}")
    unknown = sorted(set(config) - set(entry["required_fields"]) - set(entry["optional_fields"]))
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown fields: {', '.join(unknown)}")
    if _active_install(db, current_user.organization_id, integration_name) is not None:
        raise HTTPException(status_code=409, detail="Integration is already installed")

    try:
        stored = _split_config({}, entry, config)
    except SecretBoxNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    integration = Integration(
        organization_id=current_user.organization_id,
        name=integration_name,
        category=entry["category"],
        description=entry["label"],
        config=stored,
        is_active=True,
        installed_at=datetime.utcnow(),
    )
    db.add(integration)
    db.commit()
    db.refresh(integration)
    return {"status": "installed", "integration_id": str(integration.id)}


# List installed integrations
@router.get("/installed")
async def list_installed_integrations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List this organization's active integrations (secrets masked)"""
    rows = db.query(Integration).filter(
        Integration.organization_id == current_user.organization_id,
        Integration.is_active.is_(True),
    ).order_by(Integration.installed_at.desc()).all()
    return [_integration_view(row) for row in rows]


# Uninstall integration (deactivates it; the row and its history are kept)
@router.post("/integrations/{integration_id}/uninstall")
async def uninstall_integration(
    integration_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Uninstall an integration. Its stored configuration is kept, but it stops being active."""
    integration = _get_integration(db, current_user, integration_id)
    if not integration.is_active:
        raise HTTPException(status_code=409, detail="Integration is not installed")
    integration.is_active = False
    integration.updated_at = datetime.utcnow()
    db.commit()
    return {"status": "uninstalled", "integration_id": str(integration.id)}


# Read integration configuration (secrets masked)
@router.get("/integrations/{integration_id}/config")
async def get_integration_configuration(
    integration_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get an integration's configuration. Secret values are masked."""
    integration = _get_integration(db, current_user, integration_id)
    return _integration_view(integration)


# Update integration configuration
@router.put("/integrations/{integration_id}/config")
async def update_integration_configuration(
    integration_id: UUID,
    updates: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update an integration's configuration. Send null or an empty string to clear a field."""
    integration = _get_integration(db, current_user, integration_id)
    entry = get_entry(integration.name)
    allowed = set(entry["required_fields"]) | set(entry["optional_fields"]) if entry else set()
    unknown = sorted(set(updates) - allowed)
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown fields: {', '.join(unknown)}")
    try:
        integration.config = _split_config(integration.config or {}, entry, updates)
    except SecretBoxNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    integration.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(integration)
    return _integration_view(integration)


# Test the live connection of an installed integration
@router.post("/integrations/{integration_id}/test")
async def test_integration_connection(
    integration_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Check the stored credentials against the provider"""
    integration = _get_integration(db, current_user, integration_id)
    if not integration.is_active:
        raise HTTPException(status_code=409, detail="Integration is not installed")
    checker = CONNECTION_TESTS.get(integration.name)
    if checker is None:
        raise HTTPException(
            status_code=400,
            detail=f"A connection test is not available for {integration.name}",
        )
    token = (integration.config or {}).get("secrets", {}).get("api_key")
    if not token:
        raise HTTPException(status_code=422, detail="No api_key is stored for this integration")
    try:
        api_key = decrypt_secret(token)
    except SecretDecryptionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        connected, detail = checker(api_key)
    except ConnectionCheckError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    now = datetime.utcnow()
    integration.last_synced_at = now if connected else integration.last_synced_at
    integration.updated_at = now
    db.commit()
    return {"integration_id": str(integration.id), "connected": connected, "detail": detail}


# Available extensions with this organization's install state
@router.get("/extensions")
async def list_extensions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List every catalog extension and whether the organization has it installed"""
    installed = {
        row.name
        for row in db.query(Integration).filter(
            Integration.organization_id == current_user.organization_id,
            Integration.is_active.is_(True),
        ).all()
    }
    return {"extensions": [_catalog_view(e, e["name"] in installed) for e in CATALOG.values()]}


# Create API key
@router.post("/keys")
async def create_api_key(
    key_data: dict,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create API key for developers"""
    try:
        api_key = APIKey(
            organization_id=current_user.organization_id,
            name=key_data.get("name"),
            key=APIKey.generate_key(),
            scopes=key_data.get("scopes", [])
        )
        db.add(api_key)
        db.commit()
        db.refresh(api_key)
        return {"key": api_key.key, "id": api_key.id}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# List API keys
@router.get("/keys")
async def list_api_keys(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List API keys"""
    return db.query(APIKey).filter(
        APIKey.organization_id == current_user.organization_id
    ).all()

# Create webhook
@router.post("/webhooks")
async def create_webhook(
    webhook_data: dict,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create webhook endpoint"""
    try:
        webhook = Webhook(
            organization_id=current_user.organization_id,
            url=webhook_data.get("url"),
            event_types=webhook_data.get("event_types", []),
            is_active=True
        )
        db.add(webhook)
        db.commit()
        db.refresh(webhook)
        return webhook
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# List webhooks
@router.get("/webhooks")
async def list_webhooks(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List webhooks"""
    return db.query(Webhook).filter(
        Webhook.organization_id == current_user.organization_id
    ).all()

# Public API documentation
@router.get("/docs")
async def get_api_docs():
    """Get API documentation for developers"""
    return {
        "version": "1.0.0",
        "endpoints": {
            "appointments": "/api/v1/appointments",
            "customers": "/api/v1/customers",
            "payments": "/api/v1/payments",
            "messaging": "/api/v1/messaging",
            "ai": "/api/v1/ai"
        },
        "auth": "Bearer token",
        "rate_limit": "1000 requests/hour"
    }

# SDK downloads
@router.get("/sdks")
async def get_sdks():
    """Get SDK downloads"""
    return {
        "sdks": [
            {"language": "Python", "url": "/sdks/glacier-ai-sdk-python.tar.gz"},
            {"language": "JavaScript", "url": "/sdks/glacier-ai-sdk-js.tar.gz"},
            {"language": "Go", "url": "/sdks/glacier-ai-sdk-go.tar.gz"},
            {"language": "Ruby", "url": "/sdks/glacier-ai-sdk-ruby.tar.gz"}
        ]
    }
