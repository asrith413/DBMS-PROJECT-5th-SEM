from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.dependencies import AdminUser, CurrentUser, DatabaseSession
from app.models import AuditCheckpoint, AuditLog, Incident, Role
from app.schemas.resources import AuditLogRead, AuditVerification
from app.services.audit_service import create_audit_checkpoint, verify_audit_chain
from app.services.permission_service import require_incident_access


router = APIRouter(prefix="/audit", tags=["Audit Logs"])


@router.get("", response_model=list[AuditLogRead])
def list_audit_logs(
    current_user: CurrentUser,
    db: DatabaseSession,
    incident_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[AuditLog]:
    query = select(AuditLog).options(joinedload(AuditLog.performer))
    if incident_id is not None:
        incident = db.get(Incident, incident_id)
        if incident is None:
            raise HTTPException(status_code=404, detail="Incident not found.")
        require_incident_access(db, incident, current_user)
        if current_user.role == Role.REPORTER:
            raise HTTPException(status_code=403, detail="Audit records require analyst access.")
        query = query.where(AuditLog.incident_id == incident_id)
    elif current_user.role != Role.ADMIN:
        raise HTTPException(status_code=403, detail="Only administrators can list all audit records.")
    return list(db.scalars(query.order_by(AuditLog.log_id.desc()).limit(limit)).all())


@router.get("/verify", response_model=AuditVerification)
def verify_integrity(_: AdminUser, db: DatabaseSession) -> dict[str, object]:
    return verify_audit_chain(db)


@router.post("/checkpoint")
def create_checkpoint(current_admin: AdminUser, db: DatabaseSession) -> dict[str, object]:
    checkpoint = create_audit_checkpoint(db, created_by=current_admin.user_id)
    if checkpoint is None:
        raise HTTPException(status_code=404, detail="No audit records exist to checkpoint.")
    return {
        "checkpoint_id": checkpoint.checkpoint_id,
        "last_log_id": checkpoint.last_log_id,
        "records_count": checkpoint.records_count,
        "chain_head_hash": checkpoint.chain_head_hash,
        "checkpoint_signature": checkpoint.checkpoint_signature,
        "created_at": checkpoint.created_at.isoformat(),
    }


@router.get("/checkpoints")
def list_checkpoints(_: AdminUser, db: DatabaseSession) -> list[dict[str, object]]:
    rows = db.scalars(
        select(AuditCheckpoint).order_by(AuditCheckpoint.checkpoint_id.desc()).limit(25)
    ).all()
    return [
        {
            "checkpoint_id": row.checkpoint_id,
            "last_log_id": row.last_log_id,
            "records_count": row.records_count,
            "chain_head_hash": row.chain_head_hash,
            "checkpoint_signature": row.checkpoint_signature,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]
