"""Multi-tenant isolation + RBAC tests.

Two tenants, two admins, managers/evaluators, four candidates.
Cross-tenant and cross-candidate access must be denied via direct API.
"""
from conftest import (auth_headers, make_tenant_with_candidate,
                      register_and_login)


def _setup_two_tenants(c):
    tenant_a, admin_a, cand_a, ws_a = make_tenant_with_candidate(
        c, "tenant-a", "admin@a.local", "cand1@a.local")
    tenant_b, admin_b, cand_b, ws_b = make_tenant_with_candidate(
        c, "tenant-b", "admin@b.local", "cand1@b.local")
    return (tenant_a, admin_a, cand_a, ws_a), (tenant_b, admin_b, cand_b, ws_b)


def test_cross_tenant_workspace_denied(raw_client):
    c = raw_client
    (ta, admin_a, cand_a, ws_a), (tb, admin_b, cand_b, ws_b) = \
        _setup_two_tenants(c)
    wid_b = ws_b["task-1"]
    # Candidate A with tenant A context guessing B's workspace id
    assert c.get(f"/api/workspaces/{wid_b}",
                 headers=auth_headers(cand_a, ta["id"])).status_code == 404
    assert c.get(f"/api/workspaces/{wid_b}/files",
                 headers=auth_headers(cand_a, ta["id"])).status_code == 404
    assert c.put(f"/api/workspaces/{wid_b}/files",
                 json={"path": "main.py", "content": "pwned"},
                 headers=auth_headers(cand_a, ta["id"])).status_code == 404
    # Candidate A claiming tenant B context (not a member)
    assert c.get(f"/api/workspaces/{wid_b}",
                 headers=auth_headers(cand_a, tb["id"])).status_code == 403
    # Tenant admin A cannot read B workspace either
    assert c.get(f"/api/workspaces/{wid_b}",
                 headers=auth_headers(admin_a, ta["id"])).status_code == 404
    assert c.get(f"/api/tenants/{tb['id']}/members",
                 headers=auth_headers(admin_a, tb["id"])).status_code == 403


def test_cross_tenant_assessments_submissions_audit_denied(raw_client):
    c = raw_client
    (ta, admin_a, cand_a, ws_a), (tb, admin_b, cand_b, ws_b) = \
        _setup_two_tenants(c)
    # Assessments list is tenant-scoped
    list_a = c.get("/api/assessments",
                   headers=auth_headers(admin_a, ta["id"])).json()["assessments"]
    list_b = c.get("/api/assessments",
                   headers=auth_headers(admin_b, tb["id"])).json()["assessments"]
    assert {a["id"] for a in list_a}.isdisjoint({a["id"] for a in list_b})
    # Admin A cannot assign into B's assessment
    assert c.post(f"/api/assessments/{list_b[0]['id']}/assign",
                  json={"email": "cand1@a.local"},
                  headers=auth_headers(admin_a, ta["id"])).status_code == 404
    # Submissions/analytics/audit cross-tenant denied
    assert c.get(f"/api/tenants/{tb['id']}/submissions",
                 headers=auth_headers(admin_a, tb["id"])).status_code == 403
    assert c.get(f"/api/tenants/{tb['id']}/analytics",
                 headers=auth_headers(admin_a, ta["id"])).status_code == 403
    audit_a = c.get("/api/audit",
                    headers=auth_headers(admin_a, ta["id"])).json()["events"]
    assert audit_a and all(e["tenant_id"] == ta["id"] for e in audit_a)


def test_candidate_cannot_access_other_candidate_workspace(raw_client):
    c = raw_client
    tenant, admin, cand1, ws1 = make_tenant_with_candidate(
        c, "tenant-a", "admin@a.local", "cand1@a.local")
    cand2 = register_and_login(c, "Cand2", "cand2@a.local")
    r = c.post(f"/api/tenants/{tenant['id']}/invitations",
               json={"email": "cand2@a.local", "role": "candidate"},
               headers=auth_headers(admin, tenant["id"]))
    c.post("/api/invitations/accept",
           json={"token": r.json()["invitation_token"]},
           headers=auth_headers(cand2))
    wid = ws1["task-1"]
    assert c.get(f"/api/workspaces/{wid}",
                 headers=auth_headers(cand2, tenant["id"])).status_code == 404
    assert c.post("/api/execution/run", json={"workspace_id": wid},
                  headers=auth_headers(cand2, tenant["id"])).status_code in (403, 404)
    assert c.post("/api/submissions", json={"workspace_id": wid},
                  headers=auth_headers(cand2, tenant["id"])).status_code in (403, 404)
    # Unassigned candidate sees no tasks
    assert c.get("/api/tasks",
                 headers=auth_headers(cand2, tenant["id"])).json()["tasks"] == []


def test_rbac_candidate_cannot_use_admin_endpoints(raw_client):
    c = raw_client
    tenant, admin, cand, ws = make_tenant_with_candidate(
        c, "tenant-a", "admin@a.local", "cand@a.local")
    h = auth_headers(cand, tenant["id"])
    assert c.post("/api/assessments", json={"task_id": "task-1"},
                  headers=h).status_code == 403
    assert c.post(f"/api/tenants/{tenant['id']}/invitations",
                  json={"email": "x@a.local", "role": "candidate"},
                  headers=h).status_code == 403
    assert c.get(f"/api/tenants/{tenant['id']}/members",
                 headers=h).status_code == 403
    assert c.get("/api/audit", headers=h).status_code == 403
    assert c.get("/api/admin/users", headers=h).status_code == 403
    # Role escalation via member patch denied
    members = c.get(f"/api/tenants/{tenant['id']}/members",
                    headers=auth_headers(admin, tenant["id"])).json()["members"]
    cand_member = [m for m in members if m["email"] == "cand@a.local"][0]
    assert c.patch(
        f"/api/tenants/{tenant['id']}/members/{cand_member['membership_id']}",
        json={"role": "tenant_admin"}, headers=h).status_code == 403


def test_evaluator_reads_submissions_but_cannot_assign(raw_client):
    c = raw_client
    tenant, admin, cand, ws = make_tenant_with_candidate(
        c, "tenant-a", "admin@a.local", "cand@a.local")
    evaluator = register_and_login(c, "Eval", "eval@a.local")
    r = c.post(f"/api/tenants/{tenant['id']}/invitations",
               json={"email": "eval@a.local", "role": "evaluator"},
               headers=auth_headers(admin, tenant["id"]))
    c.post("/api/invitations/accept",
           json={"token": r.json()["invitation_token"]},
           headers=auth_headers(evaluator))
    h = auth_headers(evaluator, tenant["id"])
    assert c.get(f"/api/workspaces/{ws['task-1']}", headers=h).status_code == 200
    assert c.put(f"/api/workspaces/{ws['task-1']}/files",
                 json={"path": "main.py", "content": "x"},
                 headers=h).status_code == 403
    assert c.post("/api/assessments", json={"task_id": "task-1"},
                  headers=h).status_code == 403
    assert c.get(f"/api/tenants/{tenant['id']}/submissions",
                 headers=h).status_code == 200


def test_missing_tenant_context_denied(raw_client):
    c = raw_client
    tenant, admin, cand, ws = make_tenant_with_candidate(
        c, "tenant-a", "admin@a.local", "cand@a.local")
    assert c.get("/api/tasks",
                 headers=auth_headers(cand)).status_code == 400
    assert c.get("/api/tasks").status_code == 401
    assert c.get(f"/api/workspaces/{ws['task-1']}").status_code == 401


def test_suspended_tenant_denied_and_super_admin(raw_client):
    c = raw_client
    tenant, admin, cand, ws = make_tenant_with_candidate(
        c, "tenant-a", "admin@a.local", "cand@a.local")
    # Promote a super admin directly in DB (bootstrap path)
    from app.database.connection import SessionLocal
    from app.models import User
    super_login = register_and_login(c, "Root", "root@platform.local")
    db = SessionLocal()
    user = db.get(User, super_login["user"]["id"])
    user.is_super_admin = True
    db.commit()
    db.close()
    sh = auth_headers(super_login)
    assert c.post(f"/api/tenants/{tenant['id']}/suspend",
                  headers=sh).status_code == 200
    assert c.get("/api/tasks",
                 headers=auth_headers(cand, tenant["id"])).status_code == 403
    assert c.get("/api/tasks",
                 headers=auth_headers(admin, tenant["id"])).status_code == 403
    # Super admin can still inspect
    assert c.get(f"/api/tenants/{tenant['id']}",
                 headers=auth_headers(super_login, tenant["id"])).status_code == 200
    assert c.post(f"/api/tenants/{tenant['id']}/reactivate",
                  headers=sh).status_code == 200
    assert c.get("/api/tasks",
                 headers=auth_headers(cand, tenant["id"])).status_code == 200


def test_user_multiple_tenants_different_roles(raw_client):
    c = raw_client
    tenant_a, admin_a, cand_a, ws_a = make_tenant_with_candidate(
        c, "tenant-a", "admin@a.local", "multi@x.local")
    tenant_b, admin_b, cand_b, ws_b = make_tenant_with_candidate(
        c, "tenant-b", "admin@b.local", "other@b.local")
    # multi@x.local is candidate in A; invite as evaluator in B
    r = c.post(f"/api/tenants/{tenant_b['id']}/invitations",
               json={"email": "multi@x.local", "role": "evaluator"},
               headers=auth_headers(admin_b, tenant_b["id"]))
    assert c.post("/api/invitations/accept",
                  json={"token": r.json()["invitation_token"]},
                  headers=auth_headers(cand_a)).status_code == 200
    me = c.get("/api/auth/me", headers=auth_headers(cand_a)).json()
    roles = {m["tenant_slug"]: m["role"] for m in me["memberships"]}
    assert roles == {"tenant-a": "candidate", "tenant-b": "evaluator"}
