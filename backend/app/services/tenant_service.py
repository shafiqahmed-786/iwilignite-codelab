"""Tenant + membership management with audit logging."""
import json
import re
from urllib.parse import urlencode

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core.config import expose_dev_tokens
from ..core.security import normalize_email, valid_email
from ..database.context import is_postgres, set_context
from ..models import ROLES, Tenant, TenantMembership, User
from . import audit_service, auth_service, email_service

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,98}[a-z0-9]$")


def tenant_obj(t: Tenant) -> dict:
    return {"id": t.id, "name": t.name, "slug": t.slug, "status": t.status,
            "plan": t.plan, "config": json.loads(t.config_json or "{}"),
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None}


def create_tenant(db: Session, user: User, name: str, slug: str,
                  correlation_id="") -> dict:
    slug = (slug or "").strip().lower()
    if not _SLUG_RE.match(slug):
        raise HTTPException(status_code=422,
                            detail="Slug must be lowercase letters, digits, hyphens")
    if not (name or "").strip():
        raise HTTPException(status_code=422, detail="Tenant name is required")
    if is_postgres(db):
        # Narrow bootstrap: definer function verifies app.user_id matches
        # the creator, creates tenant + initial admin membership.
        try:
            tenant_id = db.execute(
                text("SELECT app_create_tenant(:uid, :name, :slug)"),
                {"uid": user.id, "name": name.strip(), "slug": slug}).scalar()
        except Exception as exc:
            db.rollback()
            if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
                raise HTTPException(status_code=409,
                                    detail="Tenant slug already exists")
            raise
        set_context(db, tenant_id=str(tenant_id))
        tenant = db.get(Tenant, str(tenant_id))
    else:
        if db.scalar(select(Tenant).where(Tenant.slug == slug)):
            raise HTTPException(status_code=409,
                                detail="Tenant slug already exists")
        tenant = Tenant(name=name.strip(), slug=slug)
        db.add(tenant)
        db.flush()
        db.add(TenantMembership(tenant_id=tenant.id, user_id=user.id,
                                role="tenant_admin", status="active"))
    audit_service.record(db, "tenant.created", actor_user_id=user.id,
                         tenant_id=tenant.id, resource_type="tenant",
                         resource_id=tenant.id, correlation_id=correlation_id)
    db.commit()
    return tenant_obj(tenant)


def list_members(db: Session, tenant_id: str) -> list[dict]:
    rows = db.execute(
        select(TenantMembership, User)
        .join(User, User.id == TenantMembership.user_id)
        .where(TenantMembership.tenant_id == tenant_id)
        .order_by(User.email)).all()
    return [{"membership_id": m.id, "user_id": u.id, "name": u.name,
             "email": u.email, "role": m.role, "status": m.status,
             "email_verified": bool(u.email_verified)} for m, u in rows]


def invite_member(db: Session, actor: User, tenant: Tenant, email: str,
                  role: str, correlation_id="") -> dict:
    email = normalize_email(email)
    if not valid_email(email):
        raise HTTPException(status_code=422, detail="Invalid email address")
    if role not in ROLES:
        raise HTTPException(status_code=422, detail=f"Role must be one of {ROLES}")
    existing_user = auth_service.find_user_by_email(db, email)
    if existing_user is not None:
        membership = db.scalar(select(TenantMembership).where(
            TenantMembership.tenant_id == tenant.id,
            TenantMembership.user_id == existing_user.id))
        if membership is not None and membership.status == "active":
            raise HTTPException(status_code=409,
                                detail="User is already a tenant member")
    set_context(db, user_id=actor.id, tenant_id=tenant.id)
    token = auth_service.issue_auth_token(
        db, "tenant_invite", None,
        hours=24 * 7,
        metadata={"tenant_id": tenant.id, "email": email, "role": role})
    invite_url = f"{email_service.frontend_base_url()}/accept-invitation?{urlencode({'token': token})}"
    text_body, html_body = email_service.build_invitation_email(
        invite_url, token, tenant.name, role, expiry_days=7)
    auth_service.send_email(
        email, f"You are invited to {tenant.name} on iWilignite CodeLab",
        text_body, html_body=html_body)
    audit_service.record(db, "tenant.member_invited", actor_user_id=actor.id,
                         tenant_id=tenant.id, resource_type="tenant",
                         resource_id=tenant.id,
                         metadata={"invited_email": email, "role": role},
                         correlation_id=correlation_id)
    db.commit()
    result = {"detail": "Invitation issued", "email": email, "role": role}
    if expose_dev_tokens():
        result["invitation_token"] = token
    return result


def accept_invitation(db: Session, user: User, token: str,
                      correlation_id="") -> dict:
    if is_postgres(db):
        # Definer function validates token + email match against
        # app.user_id and creates only the intended membership.
        from ..core.security import hash_token
        row = db.execute(
            text("SELECT out_tenant_id, out_role FROM app_accept_invitation(:hash)"),
            {"hash": hash_token(token)}).first()
        if row is None:
            raise HTTPException(status_code=400,
                                detail="Invalid or expired invitation")
        tenant_id, role = str(row[0]), row[1]
        set_context(db, tenant_id=tenant_id)
        tenant = db.get(Tenant, tenant_id)
        membership_id = db.scalar(select(TenantMembership.id).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user.id))
        audit_service.record(db, "tenant.invitation_accepted",
                             actor_user_id=user.id, tenant_id=tenant_id,
                             resource_type="membership",
                             resource_id=membership_id or "",
                             metadata={"role": role},
                             correlation_id=correlation_id)
        db.commit()
        return {"tenant": tenant_obj(tenant), "role": role}
    row = auth_service.consume_auth_token(db, "tenant_invite", token)
    meta = json.loads(row.metadata_json or "{}")
    if normalize_email(meta.get("email", "")) != user.email:
        raise HTTPException(status_code=403,
                            detail="Invitation was issued to a different email")
    tenant = db.get(Tenant, meta["tenant_id"])
    if tenant is None or tenant.status != "active":
        raise HTTPException(status_code=403, detail="Tenant is not active")
    membership = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == tenant.id,
        TenantMembership.user_id == user.id))
    if membership is None:
        membership = TenantMembership(tenant_id=tenant.id, user_id=user.id,
                                      role=meta["role"], status="active")
        db.add(membership)
        db.flush()
    else:
        membership.role = meta["role"]
        membership.status = "active"
    audit_service.record(db, "tenant.invitation_accepted",
                         actor_user_id=user.id, tenant_id=tenant.id,
                         resource_type="membership", resource_id=membership.id,
                         metadata={"role": meta["role"]},
                         correlation_id=correlation_id)
    db.commit()
    return {"tenant": tenant_obj(tenant), "role": meta["role"]}


def update_member_role(db: Session, actor: User, tenant: Tenant,
                       membership_id: str, role: str,
                       correlation_id="") -> dict:
    if role not in ROLES:
        raise HTTPException(status_code=422, detail=f"Role must be one of {ROLES}")
    membership = db.scalar(select(TenantMembership).where(
        TenantMembership.id == membership_id,
        TenantMembership.tenant_id == tenant.id))
    if membership is None:
        raise HTTPException(status_code=404, detail="Membership not found")
    old = membership.role
    membership.role = role
    audit_service.record(db, "tenant.member_role_changed",
                         actor_user_id=actor.id, tenant_id=tenant.id,
                         resource_type="membership", resource_id=membership.id,
                         metadata={"from": old, "to": role},
                         correlation_id=correlation_id)
    db.commit()
    return {"membership_id": membership.id, "role": role}


def remove_member(db: Session, actor: User, tenant: Tenant,
                  membership_id: str, correlation_id="") -> dict:
    membership = db.scalar(select(TenantMembership).where(
        TenantMembership.id == membership_id,
        TenantMembership.tenant_id == tenant.id))
    if membership is None:
        raise HTTPException(status_code=404, detail="Membership not found")
    if membership.user_id == actor.id:
        raise HTTPException(status_code=400,
                            detail="You cannot remove your own membership")
    membership.status = "suspended"
    audit_service.record(db, "tenant.member_removed", actor_user_id=actor.id,
                         tenant_id=tenant.id, resource_type="membership",
                         resource_id=membership.id,
                         correlation_id=correlation_id)
    db.commit()
    return {"membership_id": membership.id, "status": "suspended"}
