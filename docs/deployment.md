# Deployment and Infrastructure

**Project:** E-Commerce Platform (POC) · **Companion docs:** `ecommerce-system-design.md`, `architecture.md`, `database-design.md`
**Scope:** How the system is packaged, configured, released, hosted, secured, monitored, backed up, and scaled, from `docker-compose up` on a laptop to a shareable public demo, plus a production-style path to explain.

---

## 1. Goals and Principles

| # | Principle | Meaning here |
|---|---|---|
| 1 | **Reproducible** | Anyone can run the full stack locally with one command |
| 2 | **Same artifact everywhere** | Build a container image once; promote it through environments |
| 3 | **12-factor config** | All config via environment variables; no secrets in git |
| 4 | **Stateless app tier** | API, web, and worker can be restarted or scaled freely; state lives in Postgres/Redis/object storage |
| 5 | **Automated releases** | Merge to `main` → tests → build → deploy; migrations run as a controlled step |
| 6 | **Cheap demo, credible prod story** | Run on a small budget now; know exactly what changes at scale |
| 7 | **Recoverable** | Backups tested, rollbacks documented, health checks everywhere |

---

## 2. Environments

| Environment | Purpose | Where it runs | Data | Deploy trigger |
|---|---|---|---|---|
| **local** | Daily development | Docker Compose on your machine | Seed data | Manual |
| **ci** | Automated tests | GitHub Actions runners + service containers | Ephemeral | Every push / PR |
| **staging** | Pre-release verification, demos in progress | Small hosted instance | Seed + test data, Stripe **test mode** | Auto on merge to `main` |
| **production-demo** | The public POC link | Hosted instance | Curated demo data, Stripe **test mode** | Manual approval (tag or button) |

> Even the "production" demo uses Stripe **test mode**. No real money moves. Switching to live keys is a deliberate, documented step (section 13).

Environment parity: same images, same env-var names, same migration tool. Only values (URLs, keys, sizes) differ.

---

## 3. Deployment Options

Pick one **primary** target for the POC and keep the others as the "how it grows" story.

| | **Option A: PaaS (recommended for POC)** | **Option B: Single VM + Docker Compose** | **Option C: Cloud production-style (AWS)** |
|---|---|---|---|
| Frontend | Vercel (Next.js) | Container on the VM | ECS/Fargate or Amplify/CloudFront |
| API / Worker | Fly.io or Railway (containers) | Containers on the VM | ECS Fargate services (API + worker) |
| Postgres | Managed (Neon / Supabase / Railway / Fly Postgres) | Container + volume (backups required!) | RDS PostgreSQL (Multi-AZ optional) |
| Redis | Managed (Upstash / Railway) | Container | ElastiCache |
| Object storage | Cloudflare R2 / S3 | MinIO or S3 | S3 + CloudFront |
| TLS / domain | Automatic | Caddy (auto Let's Encrypt) | ACM + ALB + Route 53 |
| Effort | Lowest | Low–medium | Highest |
| Cost | Lowest, often free tiers | Low, one small VM | Highest |
| Best for | Fast shareable demo | Showing infra control | Explaining production architecture |

**Recommendation:** develop locally with Compose → deploy the demo to **Option A** (or B if you want to show server skills). Document **Option C** as the target architecture in the walkthrough.

> **Region tip:** choose a region near your audience (for India-based demos, a Mumbai/Singapore region). Keep the API, Postgres, and Redis in the **same region**, because cross-region DB latency will hurt more than anything else.

---

## 4. Target Topology (Production-Style Reference)

```mermaid
flowchart TB
    U([Users]) --> DNS[DNS<br/>Route 53 / Cloudflare]
    DNS --> CDN[CDN + WAF<br/>CloudFront / Cloudflare]

    subgraph Public Subnets
        ALB[Load Balancer<br/>HTTPS :443]
    end

    subgraph Private App Subnets
        WEB[Next.js service<br/>2+ tasks]
        API[FastAPI service<br/>2+ tasks, autoscale]
        WRK[Worker service<br/>1+ tasks]
    end

    subgraph Private Data Subnets
        PG[(PostgreSQL<br/>primary + replica)]
        RD[(Redis)]
    end

    S3[(Object Storage)]
    ST[Stripe]
    SM[Secrets Manager]
    OBS[Logs · Metrics · Sentry]

    CDN --> ALB
    CDN --> S3
    ALB -->|/| WEB
    ALB -->|/api, /webhooks| API
    WEB --> API
    API --> PG
    API --> RD
    API --> S3
    WRK --> PG
    WRK --> RD
    ST -->|webhooks| ALB
    API & WRK -.-> SM
    WEB & API & WRK -.-> OBS
```

**Network rules**
- Only the **CDN/ALB** is internet-facing.
- App containers live in **private subnets**; outbound internet via NAT (for Stripe/email).
- Postgres and Redis accept connections **only from the app security group**.
- Stripe webhooks hit a public path (`/api/v1/webhooks/stripe`) protected by **signature verification**, not IP allow-lists alone.

---

## 5. Containerization

### 5.1 Images

| Image | Base | Notes |
|---|---|---|
| `web` | `node:20-alpine` (multi-stage) | `next build` → run with `next start`, or `output: standalone` for a tiny image |
| `api` | `python:3.12-slim` (multi-stage) | Install deps in builder, copy venv to the runtime stage, run as non-root |
| `worker` | **Same image as `api`** | Different command; guarantees code parity |

**Image rules**
- Multi-stage builds, minimal base, **non-root user**, no dev tools in the final stage.
- Pin versions (base image tags and dependency lockfiles).
- `HEALTHCHECK` defined, `.dockerignore` maintained.
- Tag images with the **git SHA** (immutable) plus a moving tag (`staging`, `prod`).
- Scan images (Trivy) in CI.

### 5.2 Example API Dockerfile

```dockerfile
# ---- builder ----
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY apps/api/requirements.txt .
RUN pip install -r requirements.txt

# ---- runtime ----
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY apps/api/ .
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/healthz')"
CMD ["gunicorn", "app.main:app", "-k", "uvicorn.workers.UvicornWorker", "-w", "2", "-b", "0.0.0.0:8000", "--timeout", "30", "--graceful-timeout", "30"]
```

Worker uses the same image with: `CMD ["celery", "-A", "app.worker", "worker", "-l", "info", "-Q", "default,emails,indexing"]` and a separate `beat`/scheduler process (or ARQ cron).

---

## 6. Local Development (Docker Compose)

```yaml
# infra/docker-compose.yml
services:
  postgres:
    image: postgres:16
    environment:
      POSTGRES_USER: shop
      POSTGRES_PASSWORD: shop
      POSTGRES_DB: shop
    ports: ["5432:5432"]
    volumes: [pgdata:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U shop"]
      interval: 5s
      retries: 10

  redis:
    image: redis:7
    ports: ["6379:6379"]
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]

  minio:
    image: minio/minio
    command: server /data --console-address ":9001"
    environment: { MINIO_ROOT_USER: minio, MINIO_ROOT_PASSWORD: minio12345 }
    ports: ["9000:9000", "9001:9001"]
    volumes: [miniodata:/data]

  mailpit:                       # fake SMTP + web inbox
    image: axllent/mailpit
    ports: ["1025:1025", "8025:8025"]

  migrate:                       # runs once, then exits
    build: { context: .., dockerfile: infra/api.Dockerfile }
    command: alembic upgrade head
    env_file: .env.local
    depends_on: { postgres: { condition: service_healthy } }

  api:
    build: { context: .., dockerfile: infra/api.Dockerfile }
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
    env_file: .env.local
    ports: ["8000:8000"]
    depends_on:
      migrate: { condition: service_completed_successfully }
      redis:   { condition: service_healthy }

  worker:
    build: { context: .., dockerfile: infra/api.Dockerfile }
    command: celery -A app.worker worker -l info
    env_file: .env.local
    depends_on: [api]

  web:
    build: { context: .., dockerfile: infra/web.Dockerfile }
    env_file: .env.local
    ports: ["3000:3000"]
    depends_on: [api]

  stripe-cli:                    # forwards Stripe test webhooks to the local API
    image: stripe/stripe-cli
    command: listen --forward-to http://api:8000/api/v1/webhooks/stripe
    environment: { STRIPE_API_KEY: ${STRIPE_SECRET_KEY} }

volumes: { pgdata: {}, miniodata: {} }
```

**Developer commands (Makefile)**
```makefile
up:       docker compose -f infra/docker-compose.yml up -d --build
down:     docker compose -f infra/docker-compose.yml down
logs:     docker compose -f infra/docker-compose.yml logs -f api worker
migrate:  docker compose -f infra/docker-compose.yml run --rm migrate
seed:     docker compose -f infra/docker-compose.yml run --rm api python -m app.scripts.seed
test:     docker compose -f infra/docker-compose.yml run --rm api pytest -q
```

| Local URL | Service |
|---|---|
| http://localhost:3000 | Web app |
| http://localhost:8000/docs | API (OpenAPI/Swagger) |
| http://localhost:8025 | Mailpit inbox |
| http://localhost:9001 | MinIO console |

---

## 7. Configuration and Secrets

### 7.1 Environment variables

| Group | Variable | Example / Notes |
|---|---|---|
| App | `APP_ENV` | `local` / `staging` / `production` |
| | `LOG_LEVEL` | `INFO` |
| | `PUBLIC_WEB_URL`, `PUBLIC_API_URL` | Used for CORS, emails, redirects |
| | `CORS_ALLOWED_ORIGINS` | Comma-separated allow-list |
| Database | `DATABASE_URL` | `postgresql+psycopg://user:pass@host:5432/db` |
| | `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | Tune to replicas × workers |
| Redis | `REDIS_URL` | `redis://host:6379/0` |
| Auth | `JWT_SECRET` / `JWT_PRIVATE_KEY` | **Secret** |
| | `ACCESS_TOKEN_TTL_MIN`, `REFRESH_TOKEN_TTL_DAYS` | `15`, `14` |
| | `COOKIE_DOMAIN`, `COOKIE_SECURE` | `true` outside local |
| Payments | `STRIPE_SECRET_KEY` | **Secret** (test key in demo) |
| | `STRIPE_WEBHOOK_SECRET` | **Secret** |
| | `STRIPE_PUBLISHABLE_KEY` | Public, used by the web app |
| Storage | `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_REGION` | Keys are **secret** |
| Email | `SMTP_URL` or `EMAIL_API_KEY`, `EMAIL_FROM` | |
| Observability | `SENTRY_DSN`, `OTEL_EXPORTER_OTLP_ENDPOINT` | Optional |
| Business | `RESERVATION_TTL_MIN` | `15` |
| | `DEFAULT_CURRENCY` | `INR` |

### 7.2 Secret handling

| Environment | Where secrets live |
|---|---|
| local | `.env.local` (git-ignored); commit only `.env.example` with fake values |
| CI | GitHub Actions **encrypted secrets** (scoped per environment) |
| staging/prod (PaaS) | Platform secret store (`fly secrets`, Railway/Vercel env vars) |
| prod (AWS) | AWS Secrets Manager / SSM Parameter Store, injected into tasks |

**Rules:** never log secrets; rotate on suspicion or exposure; use **separate** keys per environment; add a secret scanner (gitleaks) to CI and a pre-commit hook.

---

## 8. CI/CD Pipeline

```mermaid
flowchart LR
    PR[Pull Request] --> L[Lint + Type check<br/>ruff · mypy · eslint · tsc]
    L --> UT[Unit tests]
    UT --> IT[Integration tests<br/>Postgres + Redis service containers]
    IT --> SEC[Security scan<br/>gitleaks · pip-audit · npm audit · Trivy]
    SEC --> MERGE{Merge to main}
    MERGE --> BUILD[Build + tag images :git-sha]
    BUILD --> PUSH[Push to registry]
    PUSH --> MIG1[Run migrations on staging]
    MIG1 --> DEP1[Deploy staging]
    DEP1 --> SMOKE[Smoke tests + Playwright E2E]
    SMOKE --> APPROVE{Manual approval}
    APPROVE --> MIG2[Run migrations on prod]
    MIG2 --> DEP2[Deploy prod]
    DEP2 --> VERIFY[Post-deploy health check]
    VERIFY -->|fail| RB[Rollback to previous image]
```

### 8.1 Example GitHub Actions workflow (CI)

```yaml
# .github/workflows/ci.yml
name: ci
on:
  pull_request:
  push: { branches: [main] }

jobs:
  api:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env: { POSTGRES_USER: shop, POSTGRES_PASSWORD: shop, POSTGRES_DB: shop_test }
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U shop" --health-interval 5s --health-retries 10
      redis:
        image: redis:7
        ports: ["6379:6379"]
    env:
      DATABASE_URL: postgresql+psycopg://shop:shop@localhost:5432/shop_test
      REDIS_URL: redis://localhost:6379/0
      APP_ENV: test
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12", cache: pip }
      - run: pip install -r apps/api/requirements.txt -r apps/api/requirements-dev.txt
      - run: ruff check apps/api && mypy apps/api/app
      - run: alembic -c apps/api/alembic.ini upgrade head
      - run: pytest apps/api -q --maxfail=1

  web:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: 20, cache: npm, cache-dependency-path: apps/web/package-lock.json }
      - run: npm ci --prefix apps/web
      - run: npm run lint --prefix apps/web && npm run typecheck --prefix apps/web
      - run: npm test --prefix apps/web --if-present

  security:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: gitleaks/gitleaks-action@v2
```

### 8.2 Deploy workflow (outline)

```yaml
# .github/workflows/deploy.yml
name: deploy
on:
  push: { branches: [main] }          # → staging
  workflow_dispatch:                  # → production (manual, environment-protected)
    inputs: { image_tag: { required: true } }

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: docker/login-action@v3
        with: { registry: ghcr.io, username: ${{ github.actor }}, password: ${{ secrets.GITHUB_TOKEN }} }
      - uses: docker/build-push-action@v6
        with:
          context: .
          file: infra/api.Dockerfile
          push: true
          tags: ghcr.io/${{ github.repository }}/api:${{ github.sha }}
      # …repeat for web image

  deploy-staging:
    needs: build
    runs-on: ubuntu-latest
    environment: staging
    steps:
      - run: echo "run migrations, then deploy image ${{ github.sha }} (flyctl / railway / ssh + compose)"

  deploy-prod:
    if: github.event_name == 'workflow_dispatch'
    runs-on: ubuntu-latest
    environment: production          # requires reviewer approval in repo settings
    steps:
      - run: echo "run migrations, then deploy image ${{ inputs.image_tag }}"
```

**Branching:** trunk-based, short-lived feature branches, PRs required, `main` always deployable. Protect `main` (required checks + review).

---

## 9. Release Strategy

### 9.1 Order of operations (every release)
1. **Build** immutable images tagged with the git SHA.
2. **Run DB migrations** (as a one-off job *before* new app code serves traffic).
3. **Deploy** API + worker + web (rolling or blue/green).
4. **Health gate:** `/readyz` must pass before traffic shifts.
5. **Smoke test** (login, list products, add to cart, test checkout).
6. **Rollback** if smoke fails.

### 9.2 Zero-downtime database migrations (expand → migrate → contract)

| Step | Release | Example: rename `phone` → `phone_number` |
|---|---|---|
| Expand | N | Add `phone_number` (nullable); code writes **both** columns |
| Migrate | N | Backfill old rows in batches |
| Switch | N+1 | Code reads/writes only `phone_number` |
| Contract | N+2 | Drop `phone` |

**Rules:** never ship a migration that breaks the *currently running* code; avoid long table locks; build big indexes with `CREATE INDEX CONCURRENTLY`; every migration has a tested downgrade or a documented forward-fix.

### 9.3 Deployment strategies

| Strategy | When | Notes |
|---|---|---|
| **Rolling** (default) | Normal releases | New tasks start, pass health, old drain |
| **Blue/Green** | Risky releases (Option C) | Switch ALB target group; instant rollback |
| **Feature flags** | Unfinished/risky features | Simple DB/env flag; deploy dark, enable later |

### 9.4 Rollback
- **App:** redeploy the previous image tag (one command/click).
- **DB:** forward-fix preferred; because migrations are backward compatible, the previous app version keeps working after a schema release.
- **Worker:** jobs are idempotent, so in-flight jobs can be safely retried after rollback.

---

## 10. Hosting Blueprints

### 10.1 Option A: PaaS (recommended demo)

| Component | Service | Setup notes |
|---|---|---|
| Web | **Vercel** | Connect repo, set `NEXT_PUBLIC_API_URL`, preview deployments on PRs |
| API | **Fly.io / Railway** | Container from `api` image; 1–2 instances; health check `/readyz`; `release_command` = `alembic upgrade head` |
| Worker | Same platform, separate process/service | Same image, worker command |
| Scheduler | One worker instance running beat/cron | Only **one** scheduler instance to avoid duplicate cron runs |
| Postgres | Managed (Neon/Supabase/Fly/Railway) | Enable automated backups; use a pooled connection string for the API |
| Redis | Upstash or platform add-on | TLS URL |
| Storage | Cloudflare R2 or S3 | Public read for product images via CDN domain, private for anything else |
| Domain/TLS | Platform-managed | `app.yourdomain.com` (web), `api.yourdomain.com` (API) |
| Email | Resend / SendGrid / SES | Verify sender domain (SPF/DKIM) |

> Cross-domain note: if web and API are on different subdomains, set cookies with the shared parent `COOKIE_DOMAIN`, `SameSite=Lax`, `Secure`, and configure CORS with credentials. Alternatively proxy `/api/*` through the web domain (Next.js rewrites) to keep a single origin and simplify CSRF.

### 10.2 Option B: Single VM + Docker Compose

```mermaid
flowchart LR
    I([Internet]) --> C[Caddy<br/>:80/:443 auto TLS]
    C -->|/| W[web :3000]
    C -->|/api| A[api :8000]
    A --> P[(postgres)]
    A --> R[(redis)]
    K[worker] --> P
    K --> R
    subgraph One VM · private docker network
        W
        A
        P
        R
        K
    end
    P --- V[(Block volume + nightly backup to object storage)]
```

- Small Linux VM (e.g. 2 vCPU / 4 GB) is enough for a demo.
- `docker-compose.prod.yml` mirrors local, minus dev tools, with `restart: unless-stopped`, resource limits, and **no published DB/Redis ports**.
- **Caddy** handles HTTPS automatically:
  ```
  app.example.com { reverse_proxy web:3000 }
  api.example.com { reverse_proxy api:8000 }
  ```
- Harden the VM: SSH keys only, firewall allowing only 22/80/443 (restrict 22 by IP), unattended security updates, fail2ban.
- Deploy via GitHub Actions → SSH → `docker compose pull && docker compose up -d`.
- **Trade-off to state:** single point of failure; you own backups and patching.

### 10.3 Option C: AWS production-style (explain, optionally build)

| Concern | Service |
|---|---|
| DNS / CDN / WAF | Route 53, CloudFront, AWS WAF |
| Load balancing | Application Load Balancer (path routing) |
| Compute | ECS Fargate: services `web`, `api`, `worker`, scheduled task for cron |
| Database | RDS PostgreSQL (Multi-AZ, automated backups, read replica) behind **RDS Proxy** or PgBouncer |
| Cache / queue | ElastiCache Redis |
| Storage | S3 (+ CloudFront OAC) |
| Secrets/config | Secrets Manager, SSM Parameter Store |
| Registry | ECR |
| Networking | VPC, public/private/data subnets across 2 AZs, NAT gateway, security groups |
| Observability | CloudWatch Logs/Metrics/Alarms, Sentry, optional OpenTelemetry → X-Ray/Grafana |
| IaC | **Terraform** (or AWS CDK): `network`, `data`, `compute`, `edge` modules |
| CI/CD auth | GitHub **OIDC** to assume an IAM role (no long-lived AWS keys) |

---

## 11. Networking, Domains and TLS

| Topic | Decision |
|---|---|
| Domains | `app.<domain>` (web), `api.<domain>` (API), `cdn.<domain>` (images) |
| TLS | HTTPS everywhere; auto-managed certificates; HSTS enabled |
| HTTP → HTTPS | Redirect at the edge |
| CORS | Explicit allow-list from `CORS_ALLOWED_ORIGINS`; credentials only for the web origin |
| Webhook endpoint | `POST /api/v1/webhooks/stripe`, publicly reachable, no auth cookies, **signature verified**, raw body preserved |
| Request limits | Max body size (e.g. 1 MB for JSON, larger only on signed upload URLs) |
| Timeouts | Proxy 30 s; API request budget 10 s; Stripe calls with 5–10 s timeout + retry |
| Rate limiting | Edge (coarse, per IP) + Redis (fine, per user/route); stricter on `/auth/*` and `/checkout` |
| Security headers | CSP, X-Content-Type-Options, X-Frame-Options/`frame-ancestors`, Referrer-Policy, Permissions-Policy |

---

## 12. Observability and Operations

### 12.1 The three pillars

| Pillar | Tooling | Details |
|---|---|---|
| **Logs** | JSON to stdout → platform log drain (CloudWatch / Better Stack / Loki) | `request_id`, `user_id`, `order_id`, `route`, `latency_ms`, `status`; never log PII or secrets |
| **Metrics** | Prometheus-style `/metrics` or platform metrics | See table below |
| **Traces / errors** | Sentry (errors, performance); optional OpenTelemetry | Propagate `X-Request-ID` web → API → worker |

### 12.2 Key metrics and alerts

| Metric | Alert condition (starting point) |
|---|---|
| API 5xx rate | > 2% for 5 min |
| API p95 latency | > 800 ms for 10 min |
| Checkout success rate | Drops > 20% vs 7-day baseline |
| Payment webhook failures / unprocessed events | Any `webhook_events` unprocessed > 10 min |
| Queue depth / oldest job age | > 500 jobs or > 5 min |
| Expired-reservation job lag | Not run for > 5 min |
| Outbox backlog | Pending > 1000 or oldest > 5 min |
| DB connections | > 80% of max |
| DB CPU / storage | > 80% / > 85% |
| Redis memory / evictions | Evictions > 0 on queue/cart keyspaces |
| Disk (VM option) | > 80% |

### 12.3 Health endpoints

| Endpoint | Meaning | Used by |
|---|---|---|
| `/healthz` | Process is up (no dependencies checked) | Liveness probe / container healthcheck |
| `/readyz` | DB reachable, Redis reachable, migrations at head | Load balancer / deploy gate |
| `/version` | Git SHA, build time | Verify what's running |

### 12.4 Uptime and dashboards
- External uptime check (e.g. UptimeRobot/Better Stack) on `/healthz` and a synthetic "browse product" check.
- One dashboard: traffic, errors, latency, checkout funnel, queue depth, DB health.
- Optional status page for the public demo.

---

## 13. Security Hardening Checklist (Deployment)

**Infrastructure**
- [ ] DB and Redis not publicly reachable; private network/security groups only
- [ ] Containers run as non-root; read-only filesystem where possible
- [ ] Least-privilege IAM / DB roles (the app role cannot `DROP`; migration role is separate; `order_status_history` is append-only)
- [ ] OS and base images patched; dependency audits in CI (`pip-audit`, `npm audit`, Trivy)
- [ ] Secrets in a secret store; none in images, repos, or logs
- [ ] Separate credentials per environment

**Application edge**
- [ ] HTTPS + HSTS; secure, HttpOnly, SameSite cookies
- [ ] CORS allow-list, CSRF protection for cookie auth
- [ ] Rate limiting + (optional) WAF managed rules
- [ ] Webhook signature verification and idempotent handling
- [ ] Upload validation and pre-signed URLs only

**Operations**
- [ ] Admin routes restricted (role guard; optionally IP allow-list or SSO)
- [ ] Audit log enabled for admin actions
- [ ] Backups tested (restore drill) and alerts on backup failure
- [ ] Stripe **test** keys in non-prod; live keys only in a locked-down prod secret scope

---

## 14. Backup, Recovery and Resilience

### 14.1 Backup plan

| Data | Method | Frequency | Retention |
|---|---|---|---|
| PostgreSQL | Managed automated backups + PITR (Options A/C) · or nightly `pg_dump` to object storage (Option B) | Continuous / nightly | 7–14 days (demo), 30+ (prod) |
| Object storage | Versioning enabled; cross-bucket copy optional | Continuous | 30 days for deleted versions |
| Redis | **Not backed up.** Disposable by design (cache, queue, guest carts) | n/a | n/a |
| Config / IaC | In git | Per commit | Forever |
| Secrets | Secret manager's own durability + documented recreate steps | n/a | n/a |

**Option B backup snippet**
```bash
# /etc/cron.d/pgbackup  (runs nightly at 02:00)
0 2 * * * root docker exec postgres pg_dump -U shop -Fc shop \
  | gzip | aws s3 cp - s3://shop-backups/pg/$(date +\%F).sql.gz
```

### 14.2 Recovery objectives (targets to state)

| | Demo target | Production-style target |
|---|---|---|
| **RPO** (max data loss) | ≤ 24 h (nightly dump) | ≤ 5 min (PITR) |
| **RTO** (time to restore) | ≤ 2–4 h | ≤ 30–60 min |

### 14.3 Restore drill (do it once, document it)
1. Provision a fresh Postgres.
2. Restore the latest backup.
3. Run `alembic current` to confirm the schema version.
4. Point staging at it; run smoke tests.
5. Record the time taken. That's your measured RTO.

### 14.4 Failure scenarios

| Scenario | Behaviour / Response |
|---|---|
| API instance crashes | Platform restarts it; other replicas serve traffic |
| Worker crashes | Restarts; unacked jobs retried; idempotent handlers; outbox preserves events |
| Redis down | Reads fall back to Postgres; guest carts/queue unavailable until restored; checkout correctness unaffected |
| Postgres failover | App reconnects (pool retry); brief errors; readiness check gates traffic |
| Bad release | Roll back image; migrations are backward compatible |
| Stripe outage | Checkout returns a retryable error; reservations expire safely |
| Region/AZ outage | Option C: Multi-AZ DB + tasks in 2 AZs. Demo: accept downtime |

---

## 15. Scaling and Capacity

| Layer | Scale how | Trigger |
|---|---|---|
| Web | More instances / edge caching (ISR) | CPU > 60% or latency |
| API | Horizontal replicas (stateless) | CPU > 60%, p95 latency, request queueing |
| Worker | More workers per queue | Queue depth / oldest job age |
| Postgres | Vertical resize → PgBouncer → read replica → partition large tables | CPU, IOPS, connection saturation, slow-query log |
| Redis | Vertical → managed cluster | Memory > 70% |
| Search | Move to dedicated engine | Query latency / relevance needs |
| Static/media | CDN | Always |

**Connection math (common pitfall):** `total DB connections = API replicas × workers per replica × pool size (+ overflow) + worker connections`. Keep it comfortably below Postgres `max_connections`, or put **PgBouncer** in front.

**Autoscaling policy (Option C):** target-track on CPU (~60%) for API; step-scale on SQS/Redis queue depth for workers; min 2 API tasks across 2 AZs.

### 15.1 Load testing plan (for the demo)
- **Tool:** k6 or Locust against staging.
- **Scenarios:** (1) read-heavy browse/search at target RPS, (2) cart mutations, (3) checkout burst, (4) **concurrent purchase of the last item** (must yield exactly one success).
- **Report:** p50/p95/p99, error rate, DB CPU, connection count, cache hit ratio. Save the graphs for the walkthrough.

---

## 16. Cost Awareness (rough, order-of-magnitude)

> Prices change often; treat this as a planning guide and verify current pricing before committing.

| Option | Typical monthly cost for a demo | Notes |
|---|---|---|
| A: PaaS (Vercel hobby + Fly/Railway + managed Postgres/Redis free/low tiers) | Free to low tens of USD | Free tiers may sleep or limit connections |
| B: Single VM + Compose | Low tens of USD | You manage backups and patching |
| C: AWS (Fargate + RDS + ElastiCache + NAT + ALB) | Roughly low hundreds of USD even when small | NAT gateway and ALB are fixed costs; tear down when not demoing |

**Cost controls:** shut down staging when idle, use smallest instance sizes, set budget alerts, delete unused volumes/snapshots, and cache aggressively at the CDN.

---

## 17. Infrastructure as Code and Repository Layout

```
infra/
├── docker-compose.yml            # local dev
├── docker-compose.prod.yml       # Option B production compose
├── api.Dockerfile
├── web.Dockerfile
├── caddy/Caddyfile               # Option B reverse proxy
├── fly/ or railway/              # Option A platform configs (fly.toml, etc.)
├── terraform/                    # Option C (optional)
│   ├── modules/{network,data,compute,edge}
│   └── envs/{staging,production}
├── scripts/
│   ├── backup.sh  restore.sh  rollback.sh  smoke_test.sh
└── .env.example
.github/workflows/{ci.yml,deploy.yml}
```

---

## 18. Operational Runbook (essentials)

| Situation | Steps |
|---|---|
| **Deploy a release** | Merge → CI green → staging auto-deploys → smoke OK → approve prod deploy → watch dashboards 15 min |
| **Rollback** | Redeploy previous image tag → verify `/version` + `/readyz` → note incident |
| **Checkout failing** | Check Sentry → Stripe dashboard status → `webhook_events` unprocessed → DB connection saturation → recent deploy? |
| **Orders stuck in `pending_payment`** | Run the reconciliation job manually; check webhook delivery logs in Stripe; verify `STRIPE_WEBHOOK_SECRET` |
| **Stock looks wrong** | Compare `inventory.reserved` with `SUM(quantity)` of active reservations; run the reconcile query; check the expiry job is running |
| **Queue backing up** | Check worker logs and downstream (email provider); scale workers; inspect poison messages |
| **DB slow** | `pg_stat_activity` for long queries/locks; `pg_stat_statements` for top offenders; check missing index; check connection count |
| **Restore from backup** | Follow section 14.3; swap `DATABASE_URL`; run smoke tests |
| **Rotate a secret** | Create new → update secret store → rolling restart → revoke old |

---

## 19. Going Live Checklist (when you move beyond the POC)

- [ ] Switch to Stripe **live** keys and a live webhook endpoint/secret (separate from test)
- [ ] Verify payment, refund, and dispute handling end to end
- [ ] Terms, privacy policy, refund policy pages; cookie/consent handling as required
- [ ] Tax and shipping rules implemented for target regions
- [ ] Email domain authenticated (SPF, DKIM, DMARC)
- [ ] Multi-AZ database, tested backups with PITR
- [ ] WAF/rate limits tuned; admin access restricted
- [ ] Load test passed at expected peak ×3
- [ ] On-call/alerting routes configured; runbook reviewed
- [ ] Legal/compliance review of stored personal data and retention

---

## 20. Deployment Decisions (summary)

| # | Decision | Reason |
|---|---|---|
| 1 | Containers + one image for API and worker | Parity and simpler releases |
| 2 | Docker Compose locally, PaaS for the demo | Fast to build, cheap, shareable |
| 3 | Build once, promote by git SHA | Reproducible, easy rollback |
| 4 | Migrations as a pre-deploy step, expand → migrate → contract | Zero-downtime schema changes |
| 5 | Stateless app tier, state in managed stores | Horizontal scaling and easy recovery |
| 6 | Redis treated as disposable | Simplifies backup and failure handling |
| 7 | Stripe test mode in all non-production-live environments | Safe public demo |
| 8 | Health, readiness, and version endpoints | Safe deploy gates and quick debugging |
| 9 | Secrets in platform stores, OIDC for cloud auth | No long-lived credentials in repos |
| 10 | Document the AWS target even if the demo is on PaaS | Shows production thinking without the cost |
