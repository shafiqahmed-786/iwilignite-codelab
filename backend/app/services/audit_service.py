"""Append-only security audit logging. Never logs secrets or code."""
import json

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..database.context import is_postgres
from ..models import AuditLog

_SENSITIVE_KEYS = {"password", "token", "secret", "authorization", "content",
                   "code", "cookie"}


def record(db: Session, action: str, *, actor_user_id=None, tenant_id=None,
           resource_type="", resource_id="", result="success",
           correlation_id="", metadata=None, commit=False) -> AuditLog:
    safe = {k: v for k, v in (metadata or {}).items()
            if k.lower() not in _SENSITIVE_KEYS}
    if is_postgres(db):
        # Narrow append-only path: app role has no INSERT/UPDATE/DELETE
        # on audit_logs; the definer function validates the actor.
        db.execute(text(
            "SELECT app_append_audit(:tenant, :actor, :action, :rtype, "
            ":rid, :result, :corr, CAST(:meta AS jsonb))"),
            {"tenant": tenant_id, "actor": actor_user_id, "action": action,
             "rtype": resource_type, "rid": str(resource_id or ""),
             "result": result, "corr": correlation_id or "",
             "meta": json.dumps(safe, default=str)[:2000]})
        if commit:
            db.commit()
        else:
            db.flush()
        return None
    entry = AuditLog(
        tenant_id=tenant_id, actor_user_id=actor_user_id, action=action,
        resource_type=resource_type, resource_id=str(resource_id or ""),
        result=result, correlation_id=correlation_id or "",
        metadata_json=json.dumps(safe, default=str)[:2000])
    db.add(entry)
    if commit:
        db.commit()
    else:
        db.flush()
    return entry


def audit_obj(e: AuditLog) -> dict:
    return {"id": e.id, "tenant_id": e.tenant_id,
            "actor_user_id": e.actor_user_id, "action": e.action,
            "resource_type": e.resource_type, "resource_id": e.resource_id,
            "result": e.result, "correlation_id": e.correlation_id,
            "metadata": json.loads(e.metadata_json or "{}"),
            "created_at": e.created_at.isoformat() if e.created_at else None}


def record_denial(db: Session, *, actor_user_id, target_tenant_id,
                  resource_type="", resource_id="", correlation_id="") -> None:
    """Narrow cross-tenant denial audit (fixed action, actor validated
    in DB on PostgreSQL)."""
    if is_postgres(db):
        try:
            db.execute(text(
                "SELECT app_append_denial_audit(:tenant, :rtype, :rid, :corr)"),
                {"tenant": target_tenant_id, "rtype": resource_type,
                 "rid": str(resource_id or "")[:200],
                 "corr": (correlation_id or "")[:200]})
            db.commit()
        except Exception:
            db.rollback()  # audit rejection never grants access
        return
    record(db, "authz.tenant_access_denied", actor_user_id=actor_user_id,
           tenant_id=target_tenant_id, resource_type=resource_type,
           resource_id=resource_id, result="denied",
           correlation_id=correlation_id, commit=True)
