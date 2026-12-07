"""Transaction-local RLS identity context.

Identity lives in ``session.info`` (per SQLAlchemy Session, i.e. per
request — never a global). A Session ``after_begin`` event re-applies
it with ``set_config(..., true)`` at the start of EVERY transaction,
so commits/rollbacks (which clear transaction-local settings) and
connection-pool reuse can never leak or lose identity: the next
transaction on any pooled connection gets exactly this session's
context, and a different request's session overwrites it on begin.
"""
from sqlalchemy import event, text
from sqlalchemy.orm import Session

_KEYS = ("user_id", "tenant_id", "system")


def set_context(db: Session, *, user_id=None, tenant_id=None,
                system=None) -> None:
    ctx = db.info.setdefault("rls_context",
                            {"user_id": "", "tenant_id": "", "system": "off"})
    if user_id is not None:
        ctx["user_id"] = user_id or ""
    if tenant_id is not None:
        ctx["tenant_id"] = tenant_id or ""
    if system is not None:
        ctx["system"] = "on" if system else "off"
    _apply(db)


def get_context(db: Session) -> dict:
    return dict(db.info.get("rls_context",
                            {"user_id": "", "tenant_id": "", "system": "off"}))


def is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _apply(db: Session) -> None:
    if not is_postgres(db):
        return
    ctx = get_context(db)
    db.execute(
        text("SELECT set_config('app.user_id', :uid, true), "
             "set_config('app.tenant_id', :tid, true), "
             "set_config('app.system', :sys, true)"),
        {"uid": ctx["user_id"], "tid": ctx["tenant_id"],
         "sys": ctx["system"]})


@event.listens_for(Session, "after_begin")
def _reapply_context(session, transaction, connection):
    if connection.dialect.name != "postgresql":
        return
    ctx = session.info.get("rls_context")
    if not ctx:
        ctx = {"user_id": "", "tenant_id": "", "system": "off"}
    connection.execute(
        text("SELECT set_config('app.user_id', :uid, true), "
             "set_config('app.tenant_id', :tid, true), "
             "set_config('app.system', :sys, true)"),
        {"uid": ctx["user_id"], "tid": ctx["tenant_id"],
         "sys": ctx["system"]})
