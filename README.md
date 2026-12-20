# ATLAS Workflows

**Workflow automation for UK service businesses: enquiries, quotations and follow-ups in one place, plus the cautious, policy-gated prospecting platform behind the business.**

[Live website](https://atlasworkflows.co.uk) · [Interactive demo (fictional data)](https://atlasworkflows.co.uk/demo) · [Architecture](docs/architecture.md) · [Testing](docs/testing.md) · [Engineering notes](docs/engineering-notes.md)

> This is a **portfolio repository**. The production system is private. This repository describes how it is built and includes selected engineering samples, rewritten for public review and run only on clearly labelled **fictional data**. The samples are in places stricter than the running system, because they were hardened after an independent review. The repository contains no production code paths, configuration, credentials, customer or prospect data, or commercial scoring logic.

---

## The problem

Small and mid-sized service businesses (builders, cleaners, installers, facilities firms) win work through enquiries and quotations. That work tends to leak:
- enquiries arrive by phone, email and web form, and end up in different places;
- quotes are sent and then never chased;
- nobody can see how much quoted work is still waiting for a decision.

Finding these businesses and contacting them responsibly is a second problem. UK B2B email is governed mainly by PECR and UK GDPR. ATLAS applies its own **conservative internal policy** on top: limited companies, PLCs and LLPs only, generic role addresses published on the company's own website, honest identification, immediate opt-outs, and one first contact per organisation.

> **Policy, not law.** The eligibility rules described here are ATLAS's internal choices. Several are stricter than UK rules in general, and other organisations may lawfully do things differently. Passing them does not by itself make a message lawful, and nothing in this repository is legal advice.

ATLAS Workflows addresses both:
1. **EnquiryFlow**, the customer product: an enquiry, quote and follow-up tracker with reminders and a pipeline view.
2. **The founder platform**: prospect discovery from public registers, website research, a CRM, outreach with approval gates, reply handling and revenue tracking. Everything runs fail-closed.

## Product overview

| Area | What it does |
|---|---|
| **EnquiryFlow** (customer workspaces) | Log enquiries by channel, record quotes, move them through stages (new → contacted → quote sent → awaiting response → booked/completed/lost), get follow-up tasks after a set number of days, see upcoming bookings and 7-day figures. |
| **Public interactive demo** | Nine industry scenarios. Each visitor gets a private copy of fictional data that resets after two hours. |
| **Prospect discovery** | Finds UK limited companies from public sources, researches their own websites (robots.txt respected) and proves which registered company each website belongs to. |
| **CRM** | Prospects, qualification evidence, stages, tasks, proposals, subscriptions, invoices and an audit log, in a multi-tenant workspace model. |
| **Outreach** | Drafts only for prospects that pass every internal policy rule. Founder approval, a daily cap enforced by the application on top of uniquely numbered database slots, an emergency stop, and a final re-check before every send. |
| **Replies** | Inbound mail is synced and classified (interested, walkthrough request, pricing question, not interested, unsubscribe, out of office, delivery failure, uncertain). Opt-outs become permanent suppressions. |

| Website | Interactive demo (fictional data) |
|---|---|
| ![ATLAS Workflows website](docs/screenshots/website-home.png) | ![EnquiryFlow demo](docs/screenshots/enquiryflow-demo.png) |

Both screenshots show the public website. Everything in the dashboards is fictional demo data, labelled as such on the site.

## System architecture

```mermaid
flowchart LR
    subgraph Clients
        V[Visitor browser]
        F[Founder device<br/>private network only]
    end
    subgraph VPS["Linux VPS · systemd services, resource-limited"]
        PX[TLS reverse proxy]
        WEB["Next.js 16 web app<br/>(React 19, TypeScript)"]
        PUB["FastAPI · public mode<br/>demo routes only"]
        API["FastAPI · founder API<br/>auth, tenancy, rules"]
        JOBS["Scheduled jobs<br/>(systemd timers)"]
        DB1[(SQLite<br/>public demo DB)]
        DB2[(SQLite<br/>main DB)]
        IDX[(Local registry index<br/>SQLite)]
    end
    subgraph External
        CH[Companies House API<br/>+ bulk data]
        OSM[OpenStreetMap Overpass]
        SITES[Company websites]
        SMTP[SMTP relay]
        IMAP[Business mailbox · IMAP]
        OBJ[Off-site object storage]
    end
    V --> PX --> WEB
    WEB -->|/api| PUB --> DB1
    F --> WEB
    WEB -->|/api| API --> DB2
    JOBS --> DB2
    JOBS --> IDX
    JOBS --> CH
    JOBS --> OSM
    JOBS -->|SSRF-guarded crawler| SITES
    JOBS -->|gated, capped| SMTP
    JOBS --> IMAP
    JOBS -->|encrypted transport, no-delete key| OBJ
```

More detail is in [docs/architecture.md](docs/architecture.md). The key design choices:
- **Rules are pure functions, I/O lives at the edges.** Compliance, eligibility and reply classification are side-effect free and unit-tested directly.
- **Every row belongs to a workspace (tenant).** Cross-tenant reads return 404. Public routes can only reach demo workspaces.
- **Fail closed.** Live sending needs every gate to be clear: legal documents recorded, sender identity verified, provider configured, not paused, under the cap. If live sending is switched on but a gate is not clear, the API returns the reasons and sends nothing. With live sending switched off, the application runs in simulation: no outreach email leaves the system, and approved messages are recorded and labelled as simulated, not sent.
- **Shared-host discipline.** The services run beside another workload on a 4 GB VPS, so each unit has memory and CPU caps, idle IO priority and a low OOM priority.

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, httpx |
| Data | SQLite; a separate database for the public demo; a local registry index built from bulk data |
| Frontend | Next.js 16 (App Router, standalone build), React 19, TypeScript, Tailwind CSS 4 |
| Operations | Ubuntu, systemd services and timers (no Docker, for memory reasons), Caddy (TLS), Tailscale (private admin access), rclone (off-site backups) |
| Quality | pytest (304 automated backend tests), `next build` type checking, `npm audit`, `pip-audit`; tests run again on the server before every activation |

## Companies House integration

- **Live API:** company search by SIC code and location, company profiles, filing history and accounts documents. HTTP basic auth with the key from the environment, bounded retries with backoff, and 404 treated as "no such company" rather than an error. A pattern sample is in [`registry.py`](src/atlas_showcase/registry.py).
- **Bulk data:** the free monthly company snapshot, about 5.7M rows, is streamed one compressed part at a time. Only active companies of eligible types in target sectors are kept, written to a new SQLite file and swapped in atomically. The job runs monthly at low priority within a 300 MB memory limit.
- **Identity proof.** A website is linked to a company only if the site itself prints the company number, or the exact registered name with its suffix. Matching tolerates case, `&`/"and" and punctuation, but not a name with a word missing, added or merged. The sample also handles PLC and LLP suffixes and treats a site that names more than one company as ambiguous. Sample: [`identity.py`](src/atlas_showcase/identity.py).
- **Company facts.** Dormant companies are excluded. Company size comes only from the average employee figure in machine-readable annual accounts (iXBRL), checked against the reporting period. Otherwise size is recorded as unknown, never estimated.
- **Live re-check.** Company status is checked again immediately before any email is sent.

## Automated prospect discovery and research

- **Fair scheduling.** Industry, area, data source, provider health and research budget are scheduled independently. State is saved after every step, so restarts resume where they stopped. A failing provider backs off exponentially and is retried, and an outage never permanently excludes a category. Sample: [`scheduler.py`](src/atlas_showcase/scheduler.py).
- **Safe crawling.** Every URL and every redirect hop is checked: http(s) only, no credentials, standard ports, and every resolved address must be public (no private, loopback, link-local or cloud-metadata ranges). The address is checked again as the connection is opened, and the connection goes to that exact address, so DNS rebinding cannot swap it. robots.txt is honoured, including at a redirect's destination. At most five pages per site, spaced out. Sample: [`safe_fetch.py`](src/atlas_showcase/safe_fetch.py).
- **Grounded findings.** Research records facts and the page each came from: enquiry channels, quote or booking forms, tools in use, a generic business address. Page text is never stored or reused, so instructions planted in a page can't leak into outreach.
- **Structured rejections.** Every failing rule is recorded with a primary and contributing reasons, so losses can be measured and fixed rather than guessed at.
- **Measurement.** A scheduled job records daily research, eligibility and cost figures, and writes a comparison report automatically.

## CRM and outreach approval workflow

1. **Eligibility before scoring.** This is internal policy, not a legal test: UK Ltd/PLC/LLP only, a proven identity, an active non-dormant company, a generic role address (`info@`, `hello@`…) published on the company's own website, and not suppressed or previously contacted. Sample: [`gates.py`](src/atlas_showcase/gates.py).
2. **Drafts** exist only for eligible prospects, one per prospect record per campaign.
3. **Approval** re-checks eligibility and needs a complete sender identity.
4. **Capacity** uses a numbered slot per send. Database constraints make each (day, slot) and each website domain unique. In production the daily limit itself is application code, which never assigns a slot above the cap; the sample adds a database `CHECK` for it. One contact per *domain* is not the same as one per *organisation*, since a company can have several websites, so the company number is checked as well. In production that company check is also application code; the sample makes it a database constraint too. Sample: [`ledger.py`](src/atlas_showcase/ledger.py).
5. **Final check.** Immediately before SMTP, a final check re-reads fresh state: emergency stop, pause, suppression, replies, customer status, contact history, reservation validity, policy version and company status. If anything fails, nothing is sent.

## Email delivery and reply management

- **Sending.** Mail goes through a third-party SMTP relay. Every message carries a `List-Unsubscribe` header, a reply-STOP line, the sender's identity and a privacy notice link. There is no open or click tracking.
- **Fail-safe sending.** A message is recorded as "sending" before the SMTP call, so a crash or timeout is never retried automatically. It is flagged for a human instead.
- **Provider events.** Webhooks are signature-verified. Hard bounces, complaints and unsubscribes become permanent suppressions, and a complaint stops all sending.
- **Replies.** Replies are synced over IMAP and parsed (quoted history stripped), then classified with ordered rules in which opt-out always wins. Opt-outs and refusals suppress the sender and block any pending drafts.
- **Automatic pauses.** Sending pauses automatically on any of: a hard-bounce rate above a safety margin, including a single early bounce; repeated soft failures; missing delivery webhooks; inbox sync failure; an authentication failure; a provider refusal; or an integrity check failure. Only the founder can resume.

## Security and privacy safeguards

- **Authentication.** Passwords are hashed with scrypt, and founder accounts require TOTP two-factor sign-in. Sessions use httpOnly cookies, stored as SHA-256 hashes of random tokens.
- **Request protection.** A CSRF header and an Origin allow-list protect every request. Rate limits apply to authentication and public routes. Production refuses to start with insecure settings.
- **Access.** The founder application is reachable only over a private network. The public site runs a separate process and database that serve demo routes only.
- **Isolation.** Services run as a dedicated no-shell user with `ProtectSystem=strict`, `ProtectHome` and `NoNewPrivileges`. The application code is read-only to the service, and secrets live in root-only environment files, never in the repository or on the command line.
- **Data protection.** The system holds company-level data only, minimised. Erasures and suppressions are also written to an append-only journal and re-applied after any restore, so a backup can't bring back deleted data. Retention jobs run daily.
- **Imports.** CSV imports are size-capped and validated, with spreadsheet formula injection stripped.
- **Dependencies.** npm and Python dependencies are audited on every deployment.

## Automated backups and disaster recovery

- **Daily backups.** A consistent SQLite backup runs daily, followed by retention clean-up. Copies go off-site with credentials that can write but not delete; retention is a storage lifecycle rule, so a compromised server can't wipe its own backups.
- **Restore tests.** Every week a job restores the latest backup into a scratch location, checks its integrity and records the result.
- **Monitoring.** A check every 10 minutes covers service health, backup age, off-site backup age, disk and database integrity.
- **Deployment.** Each deploy builds locally, runs the full test suite and dependency audits, ships, runs the tests again on the server, and only then swaps the code in. The previous release is kept for a one-command rollback, and database backups are taken before schema-affecting releases.

## Software testing

- **Coverage.** 304 automated backend tests (pytest) cover compliance rules, tenancy isolation, authentication and two-factor sign-in, CSV parsing, research safety (SSRF, redirects, robots.txt, prompt-injection text), Companies House parsing, scheduling fairness and provider outages, the capacity ledger under races, late opt-outs at four points of the send path, crash-mid-send behaviour, a 30-day simulation across daylight-saving changes, and backup and restore.
- **External services.** All external services are replaced with in-process fakes (`httpx.MockTransport`, injected resolvers, clocks and SMTP stand-ins), so the suite needs no network access and is deterministic.
- **This repository.** It has its own 256 test cases for the showcase modules, including races between real threads and processes. A CI workflow is included to run them on Python 3.11 to 3.13.

See [docs/testing.md](docs/testing.md).

## Try the showcase

```sh
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install --require-hashes -r requirements.lock # exact, hash-checked versions
pip install --no-deps -e .
pytest -q                                         # 256 test cases, no network needed
python -m atlas_showcase.demo                     # end-to-end run on fictional companies
```

The demo looks up fictional companies in a fictional registry, served through the same HTTP client code as the real integration. It proves each website's identity, applies the internal policy gates and reserves capacity in the ledger. It never sends anything.

```
website                       identity         outcome
northwind-roofing.example     verified_number  eligible: reserved slot 1
brightpath-cleaning.example   verified_name    eligible: reserved slot 2
kestrel-glazing.example       verified_number  eligible: daily capacity reached, kept for tomorrow
holloway-solar.example        verified_number  rejected: Company files dormant accounts
quayside-events.example       verified_number  rejected: Company not active (+1 more)
fernhill-fab.example          verified_number  rejected: Previously contacted
orchardlane-plumbing.example  not_found        rejected: Website does not prove which company it is
cedarstone-build.example      verified_name    rejected: Only a named-person address
tidewater-fm.example          verified_number  rejected: Address not published on the organisation's own website
quiet-gardens.example         -                rejected: On the suppression list (+3 more)
```

All names, numbers and domains are invented. Domains use the reserved `.example` TLD, and company numbers use the prefix `ZZ`, which Companies House does not issue.

## Engineering challenges and lessons

Some highlights; the full write-up is in [docs/engineering-notes.md](docs/engineering-notes.md).
- **A scheduling bug hidden by parity.** One cursor chose both the industry and the data source, so about half the industry/source pairs were never scheduled. The fix was to schedule each dimension independently, measure fairness on work done, charge a query that returns nothing at the average rate so an empty category can't take over, and add exhaustive tests over every pair.
- **Stale reads in a safety check.** The pre-send check read pause state through a session that did not expire on commit, so a pause from another process could have been missed. A test that injects a pause at each step of the send path found it.
- **Measure the funnel before tuning thresholds.** Most lost prospects failed on "no generic address on the company's own site", not on the score, so lowering the score threshold would have changed little.
- **Small machines need explicit budgets.** Memory and CPU caps, streaming the bulk data one part at a time, and atomic file swaps kept a 5.7M-row import within 300 MB beside another production workload.

## Roadmap

**Built and running:** the website and interactive demo; the EnquiryFlow customer workspace; the founder CRM; discovery and research; gated outreach with reply handling; backups, restore tests and monitoring.

**Planned or pending decisions:**
- automated first-contact outreach at a small daily cap. It is built and fail-closed, but stays switched off pending legal and provider sign-off and a measurement programme;
- transactional email for customers;
- self-service onboarding and billing;
- PostgreSQL and a shared rate limiter if the service ever needs more than one worker.

**Commercial status:** early stage. This repository makes no claims about customers, revenue or conversion rates.

## My role and how this was built

I founded ATLAS Workflows and own the product, the business and its operation. I defined the problem and the product, set the requirements and the internal outreach policy (informed by PECR, UK GDPR and provider policies), made the architecture, hosting and vendor decisions, reviewed changes, ran the deployments and operations, and decided what ships.

**AI-assisted development:** most of the code and tests were written with an AI coding assistant (Claude Code, by Anthropic), working under my direction and review. The showcase modules in this repository were also produced that way, as sanitised re-implementations of production patterns. I'm disclosing this because it describes how the system was actually built.

## Repository contents

```
README.md                 this overview
docs/architecture.md      components, data model, request and job flows (Mermaid)
docs/testing.md           test strategy and what is covered
docs/engineering-notes.md challenges and lessons in more depth
docs/screenshots/         public website and demo (fictional data)
src/atlas_showcase/       sanitised engineering samples (normalise, identity, registry, safe_fetch, scheduler, ledger, gates, demo)
data/                     FICTIONAL demo data
requirements.lock         exact dependency versions with hashes
tests/                    tests for the samples
.github/workflows/        CI: tests and demo on Python 3.11 to 3.13
```

## Licence

No licence has been granted yet. All rights reserved. You may read the code here, but reuse requires permission.
