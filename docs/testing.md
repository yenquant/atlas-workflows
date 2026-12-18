# Testing

## Production suite (private repository)

These are the figures at the time of writing:
- **304 automated backend tests**, from 173 test functions, some of them parametrised;
- about 3,100 lines of test code across 8 files;
- the full suite runs in about 2–4 minutes.

It runs:
1. locally before every deployment;
2. on the server, against the exact files being shipped, before they are activated. A failure stops the deployment.

The frontend is type-checked by `next build`. npm and Python dependencies are audited (`npm audit`, `pip-audit`) on every deployment.

### Principles

- **No network in tests.** HTTP goes through `httpx.MockTransport`, DNS through injected resolvers, time through injected clocks, and SMTP and IMAP through in-process stand-ins. The suite is deterministic and can run offline.
- **Rules are pure.** Compliance, eligibility and reply classification are side-effect-free functions, tested directly with table-driven cases.
- **Behaviour over implementation.** Tests assert outcomes: what was sent, what was blocked, which reason was recorded, what the database contains.
- **Regression tests come first.** Each defect is reproduced by a test before it is fixed. For example, the scheduling fairness tests enumerate every supported (category, source) pair.

### What is covered

| Area | Examples |
|---|---|
| Compliance | Only corporate subscribers; generic role addresses on the organisation's own website; named-person addresses never approvable; permanent suppressions; erasures survive backup restores |
| Tenancy and auth | Cross-tenant reads return 404; roles; scrypt passwords; TOTP enrolment and verification; session expiry; CSRF and Origin checks; rate limits |
| Research safety | SSRF (private, loopback, link-local and metadata addresses, IPv4-mapped IPv6); every redirect hop re-validated; robots.txt at origin and destination; prompt-injection text on pages is never stored |
| Registry | Identity by number or exact registered name; near-miss names rejected; annual accounts versus administrative filings; employee figures tied to the reporting period; dormant versus "no accounts yet" |
| Scheduling | Every category/source pair scheduled; allocation shares; provider outages and recovery; back-off; restart continuity |
| Outreach | Daily cap under concurrent reservations; one contact per organisation, ever; an opt-out or pause arriving during the registry check, message preparation, after reservation, and just before SMTP; crash mid-send never resent; timeouts treated as uncertain |
| Delivery safety | Bounce-rate and early-bounce pauses; provider suppression refusals counted separately; complaint stops sending; webhook signatures and replay |
| Time | A 30-day simulation including UK daylight-saving changes and restarts |
| Operations | Backup, restore test, retention, monitoring thresholds |

## This repository

`pytest -q` runs 39 tests over the showcase modules in under a second. CI (`.github/workflows/tests.yml`) runs the tests and the demo on Python 3.11, 3.12 and 3.13.

| File | What it checks |
|---|---|
| `test_identity.py` | Number extraction only next to a label; tolerant but exact registered-name matching; a different number disqualifies |
| `test_safe_fetch.py` | Unsafe schemes, credentials, ports and private addresses refused; each redirect hop validated; redirect loops bounded |
| `test_registry.py` | Retry with back-off on 5xx; 404 returns None; 4xx not retried; bounded retries; "no accounts" is not dormant |
| `test_scheduler.py` | Every pair used; shares follow targets; an outage never excludes a category; back-off is capped; state survives a JSON round trip |
| `test_ledger.py` | Daily cap; one contact ever; database constraints hold even if application checks are bypassed; two connections racing |
| `test_gates.py` | Each rule separately; all failures kept, most fundamental first; subdomains count as the organisation's own site |
| `test_demo.py` | The demo is deterministic, respects its cap, and uses fictional data only |
