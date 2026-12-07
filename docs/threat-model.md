# Threat Model

## Assets
Trusted test integrity, candidate code/submissions, tenant data,
credentials/sessions, audit trail, host infrastructure.

## Adversaries
Malicious candidate (code execution by design), malicious tenant member,
cross-tenant attacker with stolen IDs, credential stuffer, compromised
worker, network attacker.

## Key threats & mitigations
| Threat | Mitigation | Verified |
|---|---|---|
| pytest.py shadowing / fake JUnit | trusted runner, validation, process boundary | regression tests |
| Hook/plugin manipulation | candidate never in harness process | regression tests |
| Cross-tenant data access | membership+role deps, tenant scoping, composite FKs, PG RLS | API tests; RLS not live-tested |
| Cross-candidate workspace access | ownership checks on every operation | API tests |
| Candidate → infra network | worker network_mode none + per-job netns | in-runtime tests |
| Candidate → harness/worker process | separate UIDs, /proc protections, sweep | regression tests |
| Credential stuffing | Argon2id, lockout, short access tokens | auth tests |
| Refresh token theft/replay | rotation + reuse detection + family revocation | auth tests |
| CSRF on cookie endpoints | double-submit token | auth tests |
| Resource exhaustion | rlimits, bounded output, per-candidate/tenant concurrency + rate limits | worker/backend tests |
| Audit tampering | append-only API, no secrets/code logged | lifecycle test |

## Residual risks (stated plainly)
- Docker containers + namespaces are not VM-grade isolation; kernel
  escape compromises the (networkless, secretless) worker container.
  Use gVisor/Firecracker profile for hostile multi-tenant production.
- Correct RPC/HTTP responses are indistinguishable from correct
  implementations — that is the assessed property.
- RLS, Compose networking, seccomp/AppArmor, Google OAuth, SMTP:
  implemented/inspection-validated, not live-verified in this
  environment (no Docker/Postgres/credentials).
- No MFA, no CAPTCHA, in-memory rate limits (single backend instance);
  add Redis-backed limits + MFA for large deployments.
