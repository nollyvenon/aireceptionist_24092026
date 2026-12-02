"""Tasks: to-dos for people in the workspace, optionally linked to a contact, company or deal."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Company, Contact, Deal, Task, TaskStatusEnum, User
from app.schemas.crm import TaskCreate, TaskListResponse, TaskResponse, TaskUpdate
from app.security.feature_gate import require_crm_module
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.references import ensure_reference
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.activity_log import stage_activity
from app.services.clock import utc_now

router = APIRouter(prefix="/tasks", tags=["Tasks"], dependencies=[Depends(require_crm_module)])


async def _load(db: AsyncSession, task_id: UUID, tenant_id: UUID) -> Task:
    result = await db.execute(select(Task).where(Task.id == task_id, Task.tenant_id == tenant_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


async def _check_links(db: AsyncSession, tenant_id: UUID, *, assignee_id, contact_id, company_id, deal_id) -> None:
    await ensure_reference(db, User, assignee_id, tenant_id)
    await ensure_reference(db, Contact, contact_id, tenant_id)
    await ensure_reference(db, Company, company_id, tenant_id)
    await ensure_reference(db, Deal, deal_id, tenant_id)


@router.get("", response_model=TaskListResponse)
async def list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: str | None = Query(None, alias="status"),
    assignee_id: UUID | None = Query(None),
    contact_id: UUID | None = Query(None),
    deal_id: UUID | None = Query(None),
    overdue: bool = Query(False, description="Only open tasks whose due time has passed"),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List tasks, earliest due first. Tasks without a due time come last."""
    filters = [Task.tenant_id == tenant_id]
    if status_filter:
        if status_filter not in TaskStatusEnum.ALL:
            raise HTTPException(status_code=422, detail="Unknown task status")
        filters.append(Task.status == status_filter)
    if assignee_id:
        filters.append(Task.assignee_id == assignee_id)
    if contact_id:
        filters.append(Task.contact_id == contact_id)
    if deal_id:
        filters.append(Task.deal_id == deal_id)
    if overdue:
        filters.append(Task.status == TaskStatusEnum.OPEN)
        filters.append(Task.due_at.is_not(None))
        filters.append(Task.due_at < utc_now())

    total = (await db.execute(select(func.count(Task.id)).where(*filters))).scalar() or 0
    rows = await db.execute(
        select(Task)
        .where(*filters)
        .order_by(Task.due_at.is_(None), Task.due_at, Task.created_at)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return TaskListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[TaskResponse.model_validate(t) for t in rows.scalars().all()],
    )


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
async def create_task(
    data: TaskCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a task."""
    await _check_links(
        db,
        tenant_id,
        assignee_id=data.assignee_id,
        contact_id=data.contact_id,
        company_id=data.company_id,
        deal_id=data.deal_id,
    )
    task = Task(tenant_id=tenant_id, created_by=current_user.id, **data.model_dump())
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return TaskResponse.model_validate(task)


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get one task."""
    return TaskResponse.model_validate(await _load(db, task_id, tenant_id))


@router.patch("/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: UUID,
    data: TaskUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Change the task's details and links. Use the complete action to finish a task."""
    task = await _load(db, task_id, tenant_id)
    changes = data.model_dump(exclude_unset=True)
    await _check_links(
        db,
        tenant_id,
        assignee_id=changes.get("assignee_id"),
        contact_id=changes.get("contact_id"),
        company_id=changes.get("company_id"),
        deal_id=changes.get("deal_id"),
    )
    if "title" in changes and changes["title"] is None:
        raise HTTPException(status_code=422, detail="title cannot be empty")
    for field, value in changes.items():
        setattr(task, field, value)
    await db.commit()
    await db.refresh(task)
    return TaskResponse.model_validate(task)


@router.post("/{task_id}/complete", response_model=TaskResponse)
async def complete_task(
    task_id: UUID,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Mark an open task done and record it on the timeline of its contact, company and deal."""
    task = await _load(db, task_id, tenant_id)
    if task.status == TaskStatusEnum.DONE:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task is already complete")
    task.status = TaskStatusEnum.DONE
    task.completed_at = utc_now()
    stage_activity(
        db,
        tenant_id=tenant_id,
        kind="system",
        subject=f"Task completed: {task.title}",
        created_by=current_user.id,
        contact_id=task.contact_id,
        company_id=task.company_id,
        deal_id=task.deal_id,
    )
    await db.commit()
    await db.refresh(task)
    return TaskResponse.model_validate(task)


@router.delete("/{task_id}")
async def delete_task(
    task_id: UUID,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a task."""
    task = await _load(db, task_id, tenant_id)
    await db.delete(task)
    await db.commit()
    return {"status": "deleted"}
