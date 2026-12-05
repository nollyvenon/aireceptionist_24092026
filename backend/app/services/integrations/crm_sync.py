"""One pass of contact sync between VoiceDesk AI and Salesforce or HubSpot.

Each pass pulls remote contacts changed since the window start, then pushes local contacts changed since
the window start. Contacts are matched by email address. A link row maps each local contact to its remote
record, so a repeated sync updates the same record and never creates a duplicate.

Conflicts are resolved by the most recent modification: a remote record newer than the local one
overwrites it on pull, and a local change newer than the last remote version is pushed. Both sides keep
the last-known remote modification time on the link row, so a write made by this service is not sent
back as a change on the next pass.

A pass is bounded by MAX_RECORDS_PER_RUN. When the bound is reached the pass reports where it stopped, and
the job queue schedules the rest. The window end only advances once every record in the window is done.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import Contact, IntegrationConnection, IntegrationExternalRef
from app.services.clock import utc_now
from app.services.integrations.connections import Access, call_with_access
from app.services.integrations.crm_adapters import (
    ContactFields,
    CrmAdapter,
    HubSpotAdapter,
    RemoteContact,
    SalesforceAdapter,
)
from app.services.integrations.transport import IntegrationError, RemoteNotFoundError

EPOCH = datetime(2000, 1, 1)
ENTITY_CONTACT = "contact"
MAX_RECORDS_PER_RUN = 2000
PUSH_BATCH_SIZE = 200


@dataclass(frozen=True)
class SyncOutcome:
    pulled: int
    pushed: int
    skipped: int
    complete: bool
    pull_resume: datetime | None
    push_resume: datetime | None


def _adapter(provider: str, access: Access) -> CrmAdapter:
    if provider == "salesforce":
        if not access.instance_url:
            raise IntegrationError(
                "Salesforce did not return an instance URL. Connect again.",
                retryable=False,
            )
        return SalesforceAdapter(access.access_token, access.instance_url)
    return HubSpotAdapter(access.access_token)


async def _link_for_remote(
    db: AsyncSession, tenant_id: UUID, provider: str, remote_id: str
) -> IntegrationExternalRef | None:
    result = await db.execute(
        select(IntegrationExternalRef).where(
            IntegrationExternalRef.tenant_id == tenant_id,
            IntegrationExternalRef.provider == provider,
            IntegrationExternalRef.entity_type == ENTITY_CONTACT,
            IntegrationExternalRef.remote_id == remote_id,
        )
    )
    return result.scalars().first()


async def _link_for_local(
    db: AsyncSession, tenant_id: UUID, provider: str, local_id: UUID
) -> IntegrationExternalRef | None:
    result = await db.execute(
        select(IntegrationExternalRef).where(
            IntegrationExternalRef.tenant_id == tenant_id,
            IntegrationExternalRef.provider == provider,
            IntegrationExternalRef.entity_type == ENTITY_CONTACT,
            IntegrationExternalRef.local_id == local_id,
        )
    )
    return result.scalars().first()


async def _contact_by_email(
    db: AsyncSession, tenant_id: UUID, email: str
) -> Contact | None:
    result = await db.execute(
        select(Contact)
        .where(
            Contact.tenant_id == tenant_id, func.lower(Contact.email) == email.lower()
        )
        .order_by(Contact.created_at, Contact.id)
        .limit(1)
    )
    return result.scalars().first()


def _first_name(fields: ContactFields) -> str:
    """Local contacts need a first name. A remote record without one takes its last name, then its email."""
    return fields.first_name or fields.last_name or fields.email or "Unknown"


def _copy_into(contact: Contact, fields: ContactFields) -> None:
    """Copy the remote values that are present. An empty remote value never clears a local one."""
    if fields.first_name:
        contact.first_name = fields.first_name
    if fields.last_name:
        contact.last_name = fields.last_name
    if fields.phone:
        contact.phone = fields.phone
    if fields.job_title:
        contact.job_title = fields.job_title


async def _apply_remote(
    db: AsyncSession,
    connection: IntegrationConnection,
    remote: RemoteContact,
    now: datetime,
) -> bool:
    """Apply one remote contact. Returns True when the local contact changed."""
    tenant_id = connection.tenant_id
    provider = connection.provider
    email = remote.fields.email or ""
    link = await _link_for_remote(db, tenant_id, provider, remote.remote_id)
    if link is not None:
        contact = await db.get(Contact, link.local_id)
        if contact is None or contact.tenant_id != tenant_id:
            # The local contact was deleted. Remove the link so the record is not resurrected.
            await db.delete(link)
            return False
    else:
        contact = await _contact_by_email(db, tenant_id, email)
        if contact is None:
            contact = Contact(
                tenant_id=tenant_id,
                first_name=_first_name(remote.fields),
                last_name=remote.fields.last_name,
                email=email,
                phone=remote.fields.phone,
                job_title=remote.fields.job_title,
                source=provider,
                is_active=True,
                updated_at=remote.modified_at,
            )
            db.add(contact)
            await db.flush()
            db.add(
                IntegrationExternalRef(
                    tenant_id=tenant_id,
                    provider=provider,
                    entity_type=ENTITY_CONTACT,
                    local_id=contact.id,
                    remote_id=remote.remote_id,
                    synced_at=now,
                    remote_modified_at=remote.modified_at,
                )
            )
            return True
        existing = await _link_for_local(db, tenant_id, provider, contact.id)
        if existing is not None:
            # This local contact is already linked to a different remote record. Leave both alone.
            return False
        link = IntegrationExternalRef(
            tenant_id=tenant_id,
            provider=provider,
            entity_type=ENTITY_CONTACT,
            local_id=contact.id,
            remote_id=remote.remote_id,
            synced_at=now,
        )
        db.add(link)

    changed = False
    if contact.updated_at is None or remote.modified_at > contact.updated_at:
        _copy_into(contact, remote.fields)
        contact.updated_at = remote.modified_at
        changed = True
    if link.remote_modified_at is None or remote.modified_at > link.remote_modified_at:
        link.remote_modified_at = remote.modified_at
    link.synced_at = now
    return changed


async def _fetch_page(
    db: AsyncSession,
    connection: IntegrationConnection,
    since: datetime,
    cursor: str | None,
):
    return await call_with_access(
        db,
        connection,
        lambda access: _adapter(connection.provider, access).modified_since(
            since, cursor
        ),
    )


async def _pull(
    db: AsyncSession, connection: IntegrationConnection, since: datetime, now: datetime
) -> tuple[int, int, datetime | None, bool]:
    """Apply remote changes from `since`. Returns (changed, skipped, resume point, complete)."""
    cursor: str | None = None
    changed = 0
    skipped = 0
    last_seen: datetime | None = None
    while True:
        page, next_cursor = await _fetch_page(db, connection, since, cursor)
        for remote in page:
            if remote.fields.email is None:
                skipped += 1
            elif await _apply_remote(db, connection, remote, now):
                changed += 1
            else:
                skipped += 1
            last_seen = (
                remote.modified_at
                if last_seen is None
                else max(last_seen, remote.modified_at)
            )
            if changed + skipped >= MAX_RECORDS_PER_RUN and _moved_past(
                last_seen, since
            ):
                await db.commit()
                return changed, skipped, last_seen, False
        await db.commit()
        if next_cursor is None:
            return changed, skipped, None, True
        cursor = next_cursor


def _moved_past(cursor: datetime | None, start: datetime) -> bool:
    """Whether a pass has advanced beyond the point it started from.

    Both directions resume from an inclusive filter, so the next pass re-reads the record it stopped on. A pass that
    stopped at the bound before advancing would repeat itself forever. The bound may therefore be exceeded until the
    pass moves past its start.
    """
    return cursor is not None and cursor > start


def _needs_push(contact: Contact, link: IntegrationExternalRef | None) -> bool:
    if link is None or link.remote_modified_at is None:
        return True
    return (
        contact.updated_at is not None and contact.updated_at > link.remote_modified_at
    )


async def _resolve_remote_id(
    db: AsyncSession, connection: IntegrationConnection, fields: ContactFields
) -> str:
    """Find the remote contact with this email and update it, or create it. Returns its remote ID."""
    existing = await call_with_access(
        db,
        connection,
        lambda access: _adapter(connection.provider, access).find_by_email(
            fields.email or ""
        ),
    )
    if existing is not None:
        await call_with_access(
            db,
            connection,
            lambda access: _adapter(connection.provider, access).update(
                existing.remote_id, fields
            ),
        )
        return existing.remote_id
    return await call_with_access(
        db,
        connection,
        lambda access: _adapter(connection.provider, access).create(fields),
    )


async def _push_one(
    db: AsyncSession, connection: IntegrationConnection, contact: Contact, now: datetime
) -> bool:
    """Push one local contact. Returns True when a remote write was made."""
    if not contact.email:
        return False
    link = await _link_for_local(
        db, connection.tenant_id, connection.provider, contact.id
    )
    if not _needs_push(contact, link):
        return False
    fields = ContactFields(
        email=contact.email,
        first_name=contact.first_name,
        last_name=contact.last_name,
        phone=contact.phone,
        job_title=contact.job_title,
    )
    if connection.provider == "salesforce" and not fields.last_name:
        # Salesforce requires a last name on every contact, so this record cannot be created there.
        return False

    if link is not None:
        try:
            await call_with_access(
                db,
                connection,
                lambda access: _adapter(connection.provider, access).update(
                    link.remote_id, fields
                ),
            )
            link.remote_modified_at = now
            link.synced_at = now
            return True
        except RemoteNotFoundError:
            # The remote record was deleted. Recreate it and point the existing link at the new record.
            pass

    remote_id = await _resolve_remote_id(db, connection, fields)
    if link is None:
        db.add(
            IntegrationExternalRef(
                tenant_id=connection.tenant_id,
                provider=connection.provider,
                entity_type=ENTITY_CONTACT,
                local_id=contact.id,
                remote_id=remote_id,
                synced_at=now,
                remote_modified_at=now,
            )
        )
    else:
        link.remote_id = remote_id
        link.remote_modified_at = now
        link.synced_at = now
    return True


async def _push(
    db: AsyncSession, connection: IntegrationConnection, since: datetime, now: datetime
) -> tuple[int, int, datetime | None, bool]:
    """Push local changes from `since`. Returns (pushed, skipped, resume point, complete)."""
    cursor_time: datetime | None = None
    cursor_id: UUID | None = None
    pushed = 0
    skipped = 0
    processed = 0
    while True:
        conditions = [Contact.tenant_id == connection.tenant_id]
        if cursor_time is None:
            conditions.append(Contact.updated_at >= since)
        else:
            conditions.append(
                or_(
                    Contact.updated_at > cursor_time,
                    and_(Contact.updated_at == cursor_time, Contact.id > cursor_id),
                )
            )
        rows = (
            (
                await db.execute(
                    select(Contact)
                    .where(*conditions)
                    .order_by(Contact.updated_at, Contact.id)
                    .limit(PUSH_BATCH_SIZE)
                )
            )
            .scalars()
            .all()
        )
        if not rows:
            await db.commit()
            return pushed, skipped, None, True
        for contact in rows:
            cursor_time, cursor_id = contact.updated_at, contact.id
            if await _push_one(db, connection, contact, now):
                pushed += 1
            else:
                skipped += 1
            processed += 1
            if processed >= MAX_RECORDS_PER_RUN and _moved_past(cursor_time, since):
                await db.commit()
                return pushed, skipped, cursor_time, False
        await db.commit()


async def run_sync(
    db: AsyncSession,
    connection: IntegrationConnection,
    *,
    pull_since: datetime | None,
    push_since: datetime | None,
) -> SyncOutcome:
    """One bounded pass: pull, then push. A None start means that direction already finished in an earlier pass.

    The caller decides what to do with the resume points: a resume point is None once its direction is done.
    """
    if pull_since is None:
        pulled, pull_resume, pull_done = 0, None, True
    else:
        pulled, _, pull_resume, pull_done = await _pull(
            db, connection, pull_since, utc_now()
        )
    if push_since is None:
        pushed, skipped, push_resume, push_done = 0, 0, None, True
    else:
        pushed, skipped, push_resume, push_done = await _push(
            db, connection, push_since, utc_now()
        )
    return SyncOutcome(
        pulled=pulled,
        pushed=pushed,
        skipped=skipped,
        complete=pull_done and push_done,
        pull_resume=pull_resume,
        push_resume=push_resume,
    )
