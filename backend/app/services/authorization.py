"""Deny-by-default authentication + tenant authorization dependencies.

Ordering (RLS-safe):
1. Authenticate (JWT) -> establish app.user_id context.
2. Resolve membership via own-membership discovery policy.
3. Verify membership, then establish app.tenant_id context.
4. Tenant-scoped queries run under both contexts.
Super admins additionally get app.system='on' (server-side verified
from the user record, never from headers).
"""
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import decode_access_token
from ..database.connection import get_db
from ..database.context import set_context
from ..models import Tenant, TenantMembership, User
from . import audit_service


@dataclass
class TenantContext:
    user: User
    tenant: Tenant
    membership: TenantMembership | None  # None for super admin

    @property
    def role(self) -> str:
        return "super_admin" if self.membership is None else self.membership.role

    def require_role(self, *roles: str) -> None:
        if self.membership is None:
            return
        if self.membership.role not in roles:
            raise HTTPException(status_code=403,
                                detail="Insufficient role for this operation")


def correlation_id(request: Request) -> str:
    return getattr(request.state, "correlation_id", "")


def get_current_user(request: Request, db: Session = Depends(get_db),
                     authorization: str = Header(default="")) -> User:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    claims = decode_access_token(authorization[7:])
    # Establish authenticated identity BEFORE any protected query.
    set_context(db, user_id=claims.get("sub") or "", tenant_id="",
                system=False)
    user = db.get(User, claims.get("sub"))
    if user is None or user.status != "active":
        raise HTTPException(status_code=401, detail="Account not active")
    if user.is_super_admin:
        set_context(db, system=True)
    request.state.user = user
    return user


def require_super_admin(db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)) -> User:
    if not user.is_super_admin:
        raise HTTPException(status_code=403,
                            detail="Platform super administrator required")
    set_context(db, system=True)
    return user


def get_tenant_context(
        request: Request, db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
        x_tenant_id: str = Header(default="", alias="X-Tenant-Id")) -> TenantContext:
    if not x_tenant_id:
        raise HTTPException(status_code=400,
                            detail="X-Tenant-Id header is required")
    # Membership discovery: own-membership RLS policy (user_id context).
    membership = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == x_tenant_id,
        TenantMembership.user_id == user.id))
    if user.is_super_admin:
        set_context(db, tenant_id=x_tenant_id, system=True)
        tenant = db.get(Tenant, x_tenant_id)
        if tenant is None:
            raise HTTPException(status_code=404, detail="Tenant not found")
        return TenantContext(user=user, tenant=tenant, membership=None)
    if membership is None or membership.status != "active":
        audit_service.record_denial(
            db, actor_user_id=user.id, target_tenant_id=x_tenant_id,
            resource_type="tenant", resource_id=x_tenant_id,
            correlation_id=correlation_id(request))
        raise HTTPException(status_code=403,
                            detail="Not an active member of this tenant")
    # Membership verified -> establish tenant context, then load tenant.
    set_context(db, tenant_id=x_tenant_id)
    tenant = db.get(Tenant, x_tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    if tenant.status != "active":
        raise HTTPException(status_code=403,
                            detail=f"Tenant is {tenant.status}")
    return TenantContext(user=user, tenant=tenant, membership=membership)
