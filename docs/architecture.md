# Architecture

This document describes the production system's structure. The code itself is private; the patterns marked *sample* are re-implemented in `src/atlas_showcase/`.

## Components

```mermaid
flowchart TB
    subgraph Web["Next.js 16 (standalone build, prebuilt off-server)"]
        PUBLIC[Public site + interactive demo]
        APP[Founder app: CRM, discovery, outreach, inbox, revenue]
        CUST[Customer app: EnquiryFlow]
    end
    subgraph API["FastAPI (loopback only)"]
        AUTH[Auth: scrypt, TOTP, sessions, CSRF/Origin]
        CTX[Tenant context: workspace + role per request]
        RULES[Pure rules: eligibility, reply classification, CSV, revenue]
        DISC[Discovery + research]
        OUT[Outreach: drafts, approval, ledger, final check, SMTP]
        INBOX[Inbound: IMAP sync, webhooks, suppressions]
    end
    subgraph Jobs["systemd timers"]
        AP[Autopilot tick · 5 min]
        MON[Monitor · 10 min]
        BK[Backup + retention · daily]
        RT[Restore test · weekly]
        OFF[Off-site copy · daily]
        IDX[Registry index refresh · monthly]
        MEAS[Measurement · daily]
    end
    PUBLIC --> API
    APP --> API
    CUST --> API
    AUTH --> CTX --> RULES
    CTX --> DISC
    CTX --> OUT
    CTX --> INBOX
    Jobs --> RULES
    Jobs --> DISC
    Jobs --> OUT
    Jobs --> INBOX
```

## Request path

```
Browser ─► reverse proxy (TLS) ─► Next.js ─/api/* rewrite─► FastAPI (127.0.0.1) ─► SQLite
```

- **Same-origin API:** the API is reached through the web server's `/api` rewrite, so the session cookie can be `httpOnly` and `SameSite=Lax`, and the API never listens publicly.
- **Public site:** a separate FastAPI process in "public mode" with its own database. Every non-demo route returns 404.
- **Founder application:** reachable only over a private network.

## Tenancy

- Every row carries a `workspace_id`. Each request resolves a context from the workspace header plus a membership check.
- Fetching another tenant's row returns 404, so existence is not leaked.
- Roles: owner and member can write; viewer is read-only.
- Workspace kinds: `founder` (live operations), `demo` (synthetic), `client` (EnquiryFlow customer), `public_demo` (seed) and `demo_session` (a per-visitor copy that expires after two hours).

## Data model (simplified)

```mermaid
erDiagram
    WORKSPACE ||--o{ MEMBERSHIP : has
    USER ||--o{ MEMBERSHIP : has
    WORKSPACE ||--o{ BUSINESS : owns
    WORKSPACE ||--o{ SUPPRESSION : owns
    WORKSPACE ||--o{ CAMPAIGN : owns
    CAMPAIGN ||--o{ MESSAGE : contains
    BUSINESS ||--o{ MESSAGE : receives
    BUSINESS ||--o{ REPLY : sends
    BUSINESS ||--o{ RESEARCH_REPORT : has
    BUSINESS ||--o{ TASK : has
    WORKSPACE ||--o{ ENQUIRY : "EnquiryFlow"
    BUSINESS ||--o{ PROPOSAL : has
    PROPOSAL ||--o| SUBSCRIPTION : becomes
    SUBSCRIPTION ||--o{ INVOICE : bills
    SEND_SLOT }o--|| MESSAGE : "capacity + first-contact ledger"
    WORKSPACE ||--o{ AUDIT_LOG : records
```

Overall there are 23 tables, managed with Alembic migrations.
- `send_slot` is deliberately independent of prospect records. It keeps only the day, slot, domain and company number, so the first-contact rule survives the prospect record being deleted under retention. The (day, slot) pair and the domain are unique in the database; the daily limit and the company number are checked by the application. The public sample enforces all of them in the database.
- Suppressions and erasures are also written to an append-only journal outside the database, and are re-applied before the app starts. A restored backup therefore can't bring back erased data.

## Discovery and research flow

```mermaid
sequenceDiagram
    participant S as Scheduler (persisted state)
    participant Src as Source (registry index / registry API / map data)
    participant R as Research (SSRF-guarded, robots.txt)
    participant CH as Companies House
    participant G as Internal policy gates
    S->>S: pick category (largest deficit) and healthy source (least used / weight)
    S->>Src: query (category, area)
    Src-->>S: candidates (or error -> exponential back-off)
    loop each new candidate (dedupe on domain + company number)
        S->>R: crawl own website (≤5 pages)
        R-->>S: grounded findings + source pages
        S->>CH: verify identity (number or exact registered name), status, accounts
        S->>G: every rule -> structured reasons
    end
    S->>S: save state after every query
```

## Outreach send path

```mermaid
sequenceDiagram
    participant C as Cycle (one send at most)
    participant DB as Database
    participant P as SMTP relay
    C->>C: inbox sync, suppression sync, safety checks
    C->>C: pick eligible prospect, live company re-check
    C->>DB: reserve (day, slot) + domain  [UNIQUE constraints]
    C->>C: build message (approved wording)
    C->>DB: final check on fresh state
    alt anything changed
        C->>DB: release slot, block message with reason
    else all clear
        C->>DB: mark "sending" (commit)
        C->>P: SMTP submit
        P-->>C: accepted / refused / timeout
        C->>DB: sent | failed | uncertain (never auto-retried, pauses)
    end
```

## Operations

| Unit | Purpose | Limits |
|---|---|---|
| web, api, public | Long-running services | Memory caps of 200–300 MB, CPU quotas of 25–40% |
| autopilot | Send, discovery and report tick | 250 MB, 20% CPU, 25 min timeout |
| jobs | Backup, then retention | 300 MB |
| restore-test | Weekly restore and integrity check | 300 MB |
| monitor | Health, backup age, disk, database integrity | 150 MB |
| offsite | Off-site backup copy | Write-only credentials |
| registry index | Monthly bulk import, atomic swap | 300 MB, 25% CPU |
| measurement | Daily figures and final report | 200 MB |

All units run with low CPU weight, idle IO priority and a raised OOM score, so the co-hosted workload always wins contention. They are sandboxed with systemd (`ProtectSystem=strict`, `ProtectHome`, `NoNewPrivileges`, private /tmp).
