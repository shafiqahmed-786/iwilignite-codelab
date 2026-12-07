# Test Report — iWilignite CodeLab FINAL READY TO RUN V5

7 December 2026. Docker unavailable in sandbox: Compose runtime,
Mailpit delivery, UDP isolation, GitHub CI = NOT VERIFIED here;
verify on Windows via start-windows.ps1 / CI workflow.

| Category | Passed | Failed | Skipped | Not verified |
|---|---|---|---|---|
| Backend | 54 | 0 | 7 PG-gated (60 incl PG proven R3.3) | — |
| Worker | 77 | 0 | 0 | UDP (sandbox EPERM) |
| Frontend | 53 + typecheck/lint/build | 0 | 0 | browser visual |
| E2E | 20/20 (R3.4 stack) | 0 | — | Compose |
| Tasks | starters 7/18, 0/16, 3/16; references 18/18, 16/16, 16/16 (not shipped) | — | — | — |
| Email | SMTP config + resend endpoint tested | 0 | — | Mailpit live |
| Exploits | both blocked | — | — | — |

Note: task suites are 18/16/16 tests (not 23/23/26).
Reference solutions intentionally NOT shipped (would leak answers
to candidates); verified through worker in earlier releases.
