# E-Commerce Platform: System Design (POC)

**Status:** Draft v1 · **Author:** Om · **Purpose:** A full-stack proof of concept built solo to demonstrate end-to-end engineering: architecture, data modelling, payments, concurrency, and deployment.

---

## 1. Goals and Non-Goals

### Goals
- Working end-to-end shopping flow: browse → search → cart → checkout → pay → order tracking.
- Clean, explainable architecture with clear module boundaries.
- Correctness where it matters: **inventory, payments, order state**.
- Production-style practices: auth, validation, caching, background jobs, CI, containers, observability.
- Built in **phases**, where each phase is demoable on its own.

### Non-Goals (for the POC)
- Multi-region deployment, real multi-tenant marketplace, real money movement (Stripe **test mode** only).
- Native mobile apps, complex tax/shipping carrier integrations (mocked).
- ML-based recommendations (listed as an optional stretch phase).

---

## 2. Requirements

### 2.1 Functional
| Area | Requirements |
|---|---|
| Auth | Register, login, logout, refresh tokens, password reset, roles (`customer`, `admin`) |
| Catalog | Categories, products, variants (size/colour), images, price, stock |
| Search | Keyword search, filters (category, price, rating), sorting, pagination |
| Cart | Add/update/remove, persists for guests and logged-in users, merge on login |
| Checkout | Address, shipping method, order summary, payment |
| Payments | Card payment via Stripe (test mode), webhook confirmation, refunds (admin) |
| Orders | Order history, order detail, status timeline, cancel (before shipment) |
| Reviews | Ratings and reviews (verified purchasers only) |
| Admin | Product/category CRUD, inventory edits, order management, basic dashboard |
| Notifications | Order confirmation and shipping emails |

### 2.2 Non-Functional
| Attribute | Target (POC) |
|---|---|
| Latency | p95 < 300 ms for catalog/read APIs; < 800 ms for checkout |
| Availability | Single-region, restartable, stateless app servers |
| Consistency | **Strong** for stock, orders, payments; **eventual** for search index, caches, emails |
| Security | OWASP Top 10 aware, hashed passwords, no card data touches our servers |
| Scalability story | Horizontally scalable stateless API, read-heavy workload cached |
| Observability | Structured logs, request IDs, metrics, health checks |

### 2.3 Back-of-Envelope Scale (for the explanation, not for real load)
Design for a "small real shop" and show how it grows:
- 100K products, 50K DAU, ~10 page views/user/day → ~500K reads/day (≈ 6 RPS average, ~60 RPS peak).
- ~2% conversion → ~1K orders/day (≈ 0.01 orders/sec average; checkout is low-QPS but high-correctness).
- **Takeaway:** read-heavy → cache and index; write path is small → favour correctness over raw throughput.

---

## 3. High-Level Architecture

**Style: modular monolith** with a clean module boundary per domain, plus a separate worker process. It's much faster to build solo than microservices, and the module boundaries make later extraction possible.

```mermaid
flowchart LR
    U[Browser / Mobile Web] --> CDN[CDN + Static Assets]
    U --> FE[Next.js Frontend<br/>SSR + CSR]
    FE -->|REST/JSON| GW[Reverse Proxy<br/>Nginx / Caddy]
    GW --> API[FastAPI Backend<br/>Modular Monolith]

    subgraph Backend Modules
        AUTH[Auth]
        CAT[Catalog]
        SRCH[Search]
        CART[Cart]
        ORD[Orders]
        PAY[Payments]
        INV[Inventory]
        REV[Reviews]
        ADM[Admin]
    end
    API --- AUTH & CAT & SRCH & CART & ORD & PAY & INV & REV & ADM

    API --> PG[(PostgreSQL)]
    API --> REDIS[(Redis<br/>cache, sessions, rate limit, queue)]
    API --> S3[(Object Storage<br/>S3 / MinIO)]
    API --> SEARCH[(Search Engine<br/>Postgres FTS → OpenSearch later)]

    REDIS --> WRK[Background Worker<br/>Celery / ARQ]
    WRK --> PG
    WRK --> MAIL[Email Provider<br/>SMTP / Resend]
    WRK --> SEARCH

    API <-->|Checkout + Webhooks| STRIPE[Stripe<br/>test mode]
```

### Why these choices
| Decision | Rationale | Trade-off |
|---|---|---|
| Modular monolith | One deploy, simple transactions across orders/inventory/payments | Must enforce boundaries by discipline |
| PostgreSQL as source of truth | ACID, relational fit for orders/inventory, JSONB for flexible attributes, built-in FTS | Vertical scaling first, then read replicas |
| Redis | Caching, rate limiting, guest carts, job queue | Extra moving part; data is disposable by design |
| Stripe Checkout / Payment Intents | Card data never touches our servers (PCI scope minimal) | Dependency on a third party |
| Background worker | Emails, search indexing, order timeouts off the request path | Adds eventual consistency |
| Postgres FTS first | Zero extra infra for the POC | OpenSearch later for relevance and facets |

---

## 4. Tech Stack

| Layer | Choice | Notes |
|---|---|---|
| Frontend | **Next.js (React, TypeScript)** + Tailwind | SSR for SEO on product pages |
| State / data fetching | TanStack Query + Zustand (cart UI state) | |
| Backend | **FastAPI (Python)** + Pydantic v2 | Typed contracts, auto OpenAPI docs |
| ORM / migrations | SQLAlchemy 2.0 + Alembic | |
| Database | PostgreSQL 16 | |
| Cache / queue | Redis 7 | |
| Jobs | Celery or ARQ | |
| Payments | Stripe (test mode) | |
| Storage | MinIO locally, S3 in cloud | Pre-signed uploads |
| Containers | Docker + docker-compose | |
| CI/CD | GitHub Actions | lint → test → build → deploy |
| Hosting (demo) | Single VM / Fly.io / Railway + Vercel for frontend | Cheap, shareable demo URL |
| Observability | structlog, Prometheus metrics, Sentry | Grafana optional |

> Swap-friendly: if you'd rather use Node/NestJS or Django, the architecture, data model, and flows below stay identical.

---

## 5. Module Design

Each module owns its tables and exposes a service interface. Other modules call the service, never the tables directly.

| Module | Responsibilities | Owns tables |
|---|---|---|
| **Auth** | Registration, login, JWT access and refresh, RBAC, password reset | `users`, `refresh_tokens` |
| **Catalog** | Categories, products, variants, images, pricing | `categories`, `products`, `product_variants`, `product_images` |
| **Search** | Index build, query, filters, sorting | search index / `tsvector` columns |
| **Inventory** | Stock levels, reservations, release on timeout | `inventory`, `stock_reservations` |
| **Cart** | Cart lifecycle, guest to user merge, price re-validation | `carts`, `cart_items` (Redis for guests) |
| **Orders** | Order creation, state machine, history | `orders`, `order_items`, `order_status_history`, `addresses` |
| **Payments** | Payment intents, webhooks, refunds, idempotency | `payments`, `webhook_events` |
| **Reviews** | Ratings, verified-purchase check, aggregates | `reviews` |
| **Admin** | Back-office endpoints, dashboards | (reads others via services) |
| **Notifications** | Email templates and dispatch via worker | `notifications_log` |

Suggested repo layout:

```
ecommerce-poc/
├── apps/
│   ├── web/                 # Next.js frontend
│   └── api/                 # FastAPI backend
│       ├── app/
│       │   ├── core/        # config, security, db, logging, deps
│       │   ├── modules/
│       │   │   ├── auth/ catalog/ search/ cart/ inventory/
│       │   │   ├── orders/ payments/ reviews/ admin/ notifications/
│       │   │   │   ├── router.py  service.py  models.py  schemas.py  repo.py
│       │   └── worker/      # background tasks
│       ├── migrations/
│       └── tests/
├── infra/                   # docker-compose, nginx, CI, IaC
├── docs/                    # this file, ADRs, diagrams
└── README.md
```

---

## 6. Data Model

### 6.1 ER Diagram

```mermaid
erDiagram
    USERS ||--o{ ADDRESSES : has
    USERS ||--o{ ORDERS : places
    USERS ||--o| CARTS : owns
    USERS ||--o{ REVIEWS : writes
    CATEGORIES ||--o{ PRODUCTS : contains
    CATEGORIES ||--o{ CATEGORIES : parent_of
    PRODUCTS ||--o{ PRODUCT_VARIANTS : has
    PRODUCTS ||--o{ PRODUCT_IMAGES : has
    PRODUCTS ||--o{ REVIEWS : receives
    PRODUCT_VARIANTS ||--|| INVENTORY : tracked_by
    PRODUCT_VARIANTS ||--o{ CART_ITEMS : added_as
    PRODUCT_VARIANTS ||--o{ ORDER_ITEMS : purchased_as
    CARTS ||--o{ CART_ITEMS : contains
    ORDERS ||--o{ ORDER_ITEMS : contains
    ORDERS ||--o{ ORDER_STATUS_HISTORY : logs
    ORDERS ||--o{ PAYMENTS : paid_by
    ORDERS ||--o{ STOCK_RESERVATIONS : holds

    USERS {
        uuid id PK
        string email UK
        string password_hash
        string role
        timestamptz created_at
    }
    PRODUCTS {
        uuid id PK
        string slug UK
        string name
        text description
        uuid category_id FK
        jsonb attributes
        bool is_active
        tsvector search_vector
    }
    PRODUCT_VARIANTS {
        uuid id PK
        uuid product_id FK
        string sku UK
        int price_cents
        string currency
        jsonb options
    }
    INVENTORY {
        uuid variant_id PK
        int on_hand
        int reserved
    }
    ORDERS {
        uuid id PK
        uuid user_id FK
        string status
        int subtotal_cents
        int shipping_cents
        int tax_cents
        int total_cents
        jsonb shipping_address_snapshot
        timestamptz created_at
    }
    ORDER_ITEMS {
        uuid id PK
        uuid order_id FK
        uuid variant_id FK
        int quantity
        int unit_price_cents
        string name_snapshot
    }
    PAYMENTS {
        uuid id PK
        uuid order_id FK
        string provider_payment_id UK
        string status
        int amount_cents
        string idempotency_key UK
    }
    STOCK_RESERVATIONS {
        uuid id PK
        uuid order_id FK
        uuid variant_id FK
        int quantity
        timestamptz expires_at
    }
```

### 6.2 Key Modelling Decisions
- **Money as integer cents** plus currency code. Never floats.
- **Snapshots on orders:** copy product name, unit price, and address into the order so history never changes when the catalog does.
- **UUID primary keys** (no enumeration attacks, easy to generate client-side if needed).
- **Variants own price and SKU**; products own descriptive content.
- **`inventory.on_hand` and `inventory.reserved`**: available = `on_hand - reserved`.
- **Soft delete** (`is_active`) for products so old orders stay valid.
- **Indexes:** `products(category_id)`, `products USING GIN(search_vector)`, `orders(user_id, created_at DESC)`, `payments(provider_payment_id)`, `stock_reservations(expires_at)`.

---

## 7. API Design

REST + JSON, versioned under `/api/v1`, documented via OpenAPI. Cursor pagination for lists, standard error envelope.

| Domain | Endpoints |
|---|---|
| Auth | `POST /auth/register` · `POST /auth/login` · `POST /auth/refresh` · `POST /auth/logout` · `POST /auth/forgot-password` · `GET /me` |
| Catalog | `GET /products` · `GET /products/{slug}` · `GET /categories` · `GET /categories/{slug}/products` |
| Search | `GET /search?q=&category=&min_price=&max_price=&sort=&cursor=` · `GET /search/suggest?q=` |
| Cart | `GET /cart` · `POST /cart/items` · `PATCH /cart/items/{id}` · `DELETE /cart/items/{id}` · `POST /cart/merge` |
| Checkout / Orders | `POST /checkout` (creates order + payment intent) · `GET /orders` · `GET /orders/{id}` · `POST /orders/{id}/cancel` |
| Payments | `POST /webhooks/stripe` (signature verified) · `POST /admin/orders/{id}/refund` |
| Reviews | `GET /products/{id}/reviews` · `POST /products/{id}/reviews` |
| Admin | `/admin/products` CRUD · `/admin/inventory/{variant}` · `/admin/orders` · `/admin/dashboard` |

**Conventions**
- `Idempotency-Key` header required on `POST /checkout`.
- Error shape: `{ "error": { "code": "OUT_OF_STOCK", "message": "...", "details": {} } }`.
- Rate limiting per IP and per user (Redis token bucket), stricter on `/auth/*`.

---

## 8. Critical Flows

### 8.1 Checkout and Payment (the most important flow to explain)

```mermaid
sequenceDiagram
    autonumber
    actor C as Customer
    participant FE as Next.js
    participant API as FastAPI
    participant DB as PostgreSQL
    participant ST as Stripe
    participant W as Worker

    C->>FE: Click "Pay"
    FE->>API: POST /checkout (Idempotency-Key)
    API->>DB: BEGIN
    API->>DB: Re-validate prices, lock inventory rows (SELECT ... FOR UPDATE)
    API->>DB: Create order (PENDING_PAYMENT) + reserve stock (expires in 15 min)
    API->>DB: COMMIT
    API->>ST: Create PaymentIntent (amount, metadata.order_id, idempotency key)
    ST-->>API: client_secret
    API-->>FE: order_id + client_secret
    FE->>ST: Confirm payment (Stripe.js, card data goes to Stripe only)
    ST-->>API: Webhook payment_intent.succeeded
    API->>DB: Verify signature, dedupe by event id
    API->>DB: Order → PAID, convert reservation to stock decrement
    API->>W: Enqueue confirmation email + index update
    W-->>C: Order confirmation email
    FE->>API: Poll / GET /orders/{id}
    API-->>FE: status = PAID
```

**Rules that make it correct**
1. **Server is the source of truth for price.** The client never sends totals.
2. **Reserve, don't decrement, at checkout start.** Stock is converted to a real decrement only after the payment succeeds.
3. **Reservation expiry:** a worker releases stock for `PENDING_PAYMENT` orders after 15 minutes.
4. **Webhooks are the authority for payment status** (not the browser redirect). Verify the signature, handle duplicates idempotently, tolerate out-of-order delivery.
5. **Idempotency keys** prevent double orders from double-clicks and retries.

### 8.2 Order State Machine

```mermaid
stateDiagram-v2
    [*] --> PENDING_PAYMENT
    PENDING_PAYMENT --> PAID: payment succeeded
    PENDING_PAYMENT --> EXPIRED: reservation timeout
    PENDING_PAYMENT --> CANCELLED: user cancels
    PAID --> PROCESSING: admin picks
    PROCESSING --> SHIPPED: tracking added
    SHIPPED --> DELIVERED
    PAID --> CANCELLED: cancel before shipment (refund)
    DELIVERED --> REFUND_REQUESTED
    REFUND_REQUESTED --> REFUNDED
    EXPIRED --> [*]
    CANCELLED --> [*]
    DELIVERED --> [*]
    REFUNDED --> [*]
```

Every transition goes through one `OrderService.transition()` function that validates the move and writes to `order_status_history`.

### 8.3 Inventory Concurrency
Problem: two customers buy the last item at the same time.

- **Approach (POC):** pessimistic row lock: `SELECT ... FROM inventory WHERE variant_id = ? FOR UPDATE`, check `on_hand - reserved >= qty`, increment `reserved`, all inside one transaction.
- **Alternative (explain as an option):** an atomic conditional update: `UPDATE inventory SET reserved = reserved + :q WHERE variant_id = :id AND on_hand - reserved >= :q`, and check that one row was affected.
- **At larger scale:** per-SKU Redis counters with periodic reconciliation, or a queue per hot SKU for flash sales.

### 8.4 Guest Cart → User Cart
- Guest cart lives in Redis keyed by a signed cookie (`cart_id`), TTL 30 days.
- On login, `POST /cart/merge` combines items (sum quantities, cap by stock) into the persistent DB cart.
- Cart reads always re-price items from the catalog, so stale prices never reach checkout.

### 8.5 Search
- **Phase 1:** PostgreSQL full-text search (`tsvector` + GIN index, weighted name > category > description) with `pg_trgm` for typo tolerance.
- **Later:** OpenSearch or Meilisearch fed by an outbox, with the worker indexing on product change. Adds facets, relevance tuning, and autocomplete.
- Index updates are **eventually consistent**; product detail pages always read from Postgres.

---

## 9. Caching Strategy

| What | Where | TTL / Invalidation |
|---|---|---|
| Static assets, images | CDN | Long TTL, hashed filenames |
| Product detail page | Next.js ISR / HTTP cache | Revalidate on product update |
| Category tree, homepage lists | Redis | 5–10 min, explicit invalidation on admin edit |
| Search results (popular queries) | Redis | 60 s |
| Sessions / rate-limit counters | Redis | Short TTL |
| Cart (guest) | Redis | 30 days |
| **Never cached** | Inventory counts at checkout, order and payment state | n/a |

Pattern: **cache-aside** with explicit delete on write, plus a short TTL as a safety net.

---

## 10. Authentication and Security

- **Passwords:** Argon2id (or bcrypt) hashing, never stored in plain text.
- **Tokens:** short-lived JWT access token (15 min) + rotating refresh token (7–30 days), stored **HttpOnly, Secure, SameSite** cookies. Refresh tokens are stored hashed in DB for revocation.
- **RBAC:** `customer` / `admin` checked in dependency guards; admin routes under `/admin`.
- **Input validation:** Pydantic schemas on every endpoint; parameterised queries via the ORM.
- **Protection:** CORS allow-list, CSRF protection for cookie auth, security headers (CSP, HSTS), rate limiting, account lockout/backoff on login failures.
- **Payments:** card data handled entirely by Stripe.js. We only store the `payment_intent` id and status. Webhook signature verification is mandatory.
- **Secrets:** environment variables, never committed. Secret manager in the cloud.
- **File uploads:** pre-signed URLs, MIME/size validation, images re-encoded.
- **Audit trail:** `order_status_history` and admin action logs.

---

## 11. Background Jobs

| Job | Trigger | Notes |
|---|---|---|
| Send order confirmation / shipping email | Order events | Retries with backoff |
| Release expired reservations | Every minute (cron) | Marks orders `EXPIRED` |
| Update search index | Product change (outbox) | Idempotent upserts |
| Recompute review aggregates | New review | Denormalised `avg_rating`, `review_count` |
| Cleanup (expired tokens, carts) | Daily | |

**Outbox pattern:** domain events are written to an `outbox` table in the same transaction as the business change. The worker publishes or processes them, so nothing is lost if the process crashes after commit.

---

## 12. Deployment and DevOps

```mermaid
flowchart LR
    DEV[Developer] --> GH[GitHub]
    GH --> CI[GitHub Actions<br/>lint · type-check · tests · build]
    CI --> REG[Container Registry]
    REG --> STG[Staging]
    STG -->|manual approve| PROD[Demo / Prod]
    PROD --> OBS[Sentry · Metrics · Logs]
```

- **Local:** `docker-compose up` starts web, api, worker, postgres, redis, minio, and mailpit (fake SMTP).
- **Environments:** `local` → `staging` → `prod-demo`, configured via env vars (12-factor).
- **Migrations:** Alembic, run as a release step, backwards-compatible (expand → migrate → contract).
- **Health:** `/healthz` (liveness) and `/readyz` (DB and Redis checks).
- **Backups:** nightly `pg_dump` (or managed snapshots) for the demo environment.

---

## 13. Observability and Testing

**Observability**
- Structured JSON logs with `request_id`, `user_id`, and `order_id` correlation.
- Metrics: request rate, latency histograms, error rate, checkout success rate, queue depth, reservation expiries.
- Error tracking: Sentry. Optional tracing with OpenTelemetry.

**Testing pyramid**
| Level | Scope | Tooling |
|---|---|---|
| Unit | Services, pricing, state machine | pytest |
| Integration | API + real Postgres/Redis (testcontainers) | pytest + httpx |
| Concurrency | Parallel checkouts on the last item | pytest + asyncio |
| Contract | OpenAPI schema vs frontend types (generated client) | openapi-typescript |
| E2E | Browse → buy happy path | Playwright |
| Load (demo) | Read-heavy catalog + checkout burst | k6 / Locust |

---

## 14. Scaling Story (what to say when asked "how does this grow?")

| Bottleneck | Next step |
|---|---|
| App CPU | Run more stateless API replicas behind a load balancer |
| Read load on DB | Redis caching, then Postgres read replicas |
| Search quality / load | Move to OpenSearch / Meilisearch |
| Hot SKUs (flash sale) | Redis atomic counters + queue for checkout, virtual waiting room |
| Big tables (orders) | Partition by time, archive cold data |
| Team and domain growth | Extract modules (Payments, Inventory, Search) into services via the existing outbox events |
| Media delivery | CDN + image resizing service |

---

## 15. Risks and Open Questions

| Risk / Question | Mitigation / Default |
|---|---|
| Scope creep for a solo build | Strict phases; each is demoable; cut admin polish first |
| Stripe webhook delivery issues | Idempotent handler + reconciliation job that polls pending intents |
| Overselling under load | Row locks + concurrency tests |
| Tax and shipping complexity | Flat-rate shipping and simple tax rule in the POC |
| Which hosting for the demo? | Decide in Phase 0 (Vercel + Fly.io/Railway suggested) |
| Single currency or multi? | Single currency (INR or USD) in POC; model supports more |

---

## 16. Phased Delivery Plan

Each phase ends with something demoable.

| Phase | Name | Scope | Demo outcome |
|---|---|---|---|
| **0** | Foundation | Repo, docker-compose, CI, config, DB + migrations, auth skeleton, base UI shell | `docker-compose up` works; health checks green |
| **1** | Auth and Catalog | Register/login, categories, products, variants, images, product list and detail pages, seed data | Browse a real-looking catalog |
| **2** | Search and Cart | Postgres FTS, filters, sorting, guest + user cart, merge | Search, filter, fill a cart |
| **3** | Checkout and Payments | Inventory reservations, order creation, Stripe test payments, webhooks, state machine, order history | Complete a purchase end to end |
| **4** | Background Jobs and Notifications | Worker, emails, reservation expiry, outbox, reviews | Confirmation email arrives; abandoned checkout releases stock |
| **5** | Admin Dashboard | Product/inventory/order management, refunds, basic analytics | Admin fulfils an order |
| **6** | Hardening | Rate limiting, security headers, tests (incl. concurrency), load test, metrics, Sentry | Show test results and dashboards |
| **7** | Deploy and Polish | Cloud deploy, domain, demo data, README, architecture walkthrough | Public demo link |
| **8** *(optional)* | Smart features | Semantic/AI product search (embeddings + hybrid search), recommendations, support chatbot | "Beyond CRUD" showcase |

---

## 17. Architecture Decision Records (to write as you go)

Keep short ADRs in `docs/adr/`, as they are great talking points in a walkthrough:
1. ADR-001: Modular monolith over microservices
2. ADR-002: PostgreSQL FTS first, dedicated search engine later
3. ADR-003: Reserve-then-commit inventory model
4. ADR-004: Webhooks as the source of truth for payment state
5. ADR-005: JWT in HttpOnly cookies with refresh rotation
6. ADR-006: Outbox pattern for reliable async work

---

## 18. Demo and Walkthrough Outline

1. 30-second product tour (browse → buy).
2. Architecture diagram (Section 3) and why a modular monolith.
3. Data model highlights: snapshots, cents, variants.
4. Live checkout with a Stripe test card, then show the webhook and the order state change.
5. Concurrency demo: two buyers, one item in stock.
6. Failure story: kill the worker or delay a webhook, and show recovery.
7. Scaling story (Section 14) and what you'd do next.
