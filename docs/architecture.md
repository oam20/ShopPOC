# Architecture: System Architecture and Component Responsibilities

**Project:** E-Commerce Platform (POC) · **Companion to:** `ecommerce-system-design.md`
**Scope of this doc:** *What the pieces are, what each one is responsible for, what it must NOT do, and how they talk to each other.* Requirements, data model, and phase plan live in the system design doc.

---

## 1. Architectural Overview

### 1.1 Style
**Modular monolith + worker process**, fronted by a Next.js web app.

- One backend codebase and one deployable API, internally split into **domain modules** with strict boundaries.
- A separate **worker** process (same codebase, different entrypoint) for asynchronous work.
- External systems (Stripe, email, object storage) are reached only through **adapter interfaces**.

### 1.2 Guiding Principles
| # | Principle | What it means in practice |
|---|---|---|
| 1 | **Single source of truth** | PostgreSQL owns business state. Redis, search index, and caches are derived and disposable. |
| 2 | **Modules own their data** | Only the owning module reads/writes its tables. Others call its service interface. |
| 3 | **Stateless API** | No in-memory session state; any API replica can serve any request. |
| 4 | **Correctness on the write path, speed on the read path** | Strong consistency for stock/orders/payments; caching and eventual consistency for browsing and search. |
| 5 | **Async by default for side effects** | Emails, indexing, and cleanup never block a user request. |
| 6 | **Third parties behind adapters** | Swap Stripe/SMTP/S3 without touching domain logic. |
| 7 | **Webhooks decide payment truth** | The browser's "success" redirect is never trusted. |

---

## 2. System Context (Level 1)

Who and what interacts with the system.

```mermaid
flowchart TB
    CUST([Customer])
    ADMIN([Admin / Store Operator])

    subgraph SYS[E-Commerce Platform]
        CORE[Web App + API + Worker]
    end

    STRIPE[Stripe<br/>Payments]
    EMAIL[Email Provider<br/>SMTP / Resend]
    OBJ[Object Storage<br/>S3 / MinIO]
    MON[Monitoring<br/>Sentry · Metrics]

    CUST -->|browse, buy, track| CORE
    ADMIN -->|manage catalog, stock, orders| CORE
    CORE <-->|payment intents, refunds / webhooks| STRIPE
    CORE -->|transactional email| EMAIL
    CORE <-->|product images| OBJ
    CORE -->|errors, metrics, logs| MON
```

---

## 3. Container Architecture (Level 2)

The deployable/runnable units and the data stores.

```mermaid
flowchart LR
    B[Browser] --> CDN[CDN<br/>static + images]
    B --> WEB

    subgraph Edge
        PROXY[Reverse Proxy<br/>TLS · routing · gzip · rate-limit]
    end

    subgraph App Tier
        WEB[Next.js Web App<br/>SSR / ISR]
        API[FastAPI API<br/>stateless, N replicas]
        WRK[Worker<br/>queue consumers + scheduler]
    end

    subgraph Data Tier
        PG[(PostgreSQL<br/>system of record)]
        RD[(Redis<br/>cache · queue · rate limits · guest carts)]
        OBJ[(Object Storage)]
        IDX[(Search Index<br/>Postgres FTS → OpenSearch)]
    end

    EXT1[Stripe]
    EXT2[Email Provider]

    WEB -->|server-side fetch| API
    B -->|XHR / fetch| PROXY --> API
    EXT1 -->|webhooks| PROXY
    API --> PG
    API --> RD
    API --> OBJ
    API --> IDX
    API -->|enqueue| RD
    RD -->|dequeue| WRK
    WRK --> PG
    WRK --> IDX
    WRK --> EXT2
    API --> EXT1
```

### 3.1 Container Responsibilities

| Container | Responsibility | Scales by | State |
|---|---|---|---|
| **CDN** | Serve static assets and images close to users | Provider-managed | Cache only |
| **Reverse proxy** | TLS termination, routing (`/` → web, `/api` → API), request size limits, basic rate limiting, security headers | Replicas | Stateless |
| **Next.js web app** | Render pages (SSR/ISR for SEO), client-side interactivity, call the API, manage UI state | Replicas | Stateless |
| **FastAPI API** | Business logic, validation, auth, orchestration of modules, webhook intake | Replicas (horizontal) | Stateless |
| **Worker** | Execute background jobs, run scheduled tasks, consume outbox events | Replicas per queue | Stateless |
| **PostgreSQL** | Durable business data, transactions, FTS (Phase 1) | Vertical → read replicas | **Stateful** |
| **Redis** | Cache, job queue, rate-limit counters, guest carts, short-lived locks | Vertical / managed | Ephemeral (rebuildable) |
| **Object storage** | Product images and uploaded assets | Provider-managed | **Stateful** |
| **Search index** | Fast keyword/filter queries | Dedicated node(s) later | Derived (rebuildable from Postgres) |

---

## 4. Component Architecture (Level 3): Backend

### 4.1 Layering inside each module

```mermaid
flowchart TB
    R[Router / Controller<br/>HTTP in, schemas, auth guards] --> S[Service<br/>business rules, transactions, events]
    S --> REPO[Repository<br/>DB access, queries]
    S --> AD[Adapters<br/>Stripe · Email · Storage]
    S --> EV[Event Publisher<br/>outbox]
    REPO --> DB[(PostgreSQL)]
```

| Layer | Allowed to | Must NOT |
|---|---|---|
| **Router** | Parse/validate input, call one service method, shape the response, enforce auth/role | Contain business logic or touch the DB |
| **Service** | Enforce rules, open transactions, coordinate repos/adapters, emit events | Know about HTTP, or call another module's repository |
| **Repository** | Run queries for **its own module's** tables | Contain business rules |
| **Adapter** | Wrap a third-party API behind an interface | Leak vendor types into services |

### 4.2 Module Map and Dependencies

```mermaid
flowchart LR
    ORD[Orders] --> INV[Inventory]
    ORD --> CAT[Catalog]
    ORD --> PAY[Payments]
    ORD --> NOTIF[Notifications]
    CART[Cart] --> CAT
    CART --> INV
    SRCH[Search] --> CAT
    REV[Reviews] --> ORD
    REV --> CAT
    ADM[Admin] --> CAT
    ADM --> INV
    ADM --> ORD
    ADM --> PAY
    AUTH[Auth]
    PAY -.->|webhook result| ORD
    CORE[Core: config · db · security · logging · errors]
    ORD & CART & CAT & PAY & INV & SRCH & REV & ADM & AUTH & NOTIF --> CORE
```

**Dependency rules**
- Arrows point from **caller → callee** via the callee's **service interface**.
- **No cycles.** Where Payments must tell Orders about a webhook result, it does so by calling `OrderService.mark_paid()` through a narrow interface (or by emitting an event). It never writes Orders tables.
- `Core` depends on nothing; everything may depend on `Core`.
- `Admin` is an **orchestration layer** with no tables of its own.

---

## 5. Component Responsibilities (Detailed)

### 5.1 Frontend (Next.js)

| Component | Responsibility | Out of scope |
|---|---|---|
| **Pages / routes** | Home, category, product detail, search, cart, checkout, account, order history, admin area | Business rules |
| **Server rendering (SSR/ISR)** | SEO-friendly product/category pages, fast first paint | Per-user private data caching |
| **API client** | Typed client generated from OpenAPI; attaches credentials; central error handling | Direct DB or third-party access |
| **Server state (TanStack Query)** | Fetching, caching, invalidation of API data | Long-term persistence |
| **UI state (Zustand)** | Cart drawer, filters, ephemeral UI | Source of truth for the cart (server owns it) |
| **Checkout UI** | Collect address, render Stripe.js card element, confirm payment | Touching raw card data on our servers (Stripe.js only) |
| **Auth handling** | Login/register forms, route guards, silent refresh | Token storage in JS-readable places (cookies are HttpOnly) |

### 5.2 Edge

| Component | Responsibility |
|---|---|
| **Reverse proxy** | Terminate TLS, route traffic, cap body size, add security headers (HSTS, CSP), coarse rate limits, pass `X-Request-ID` |
| **CDN** | Cache static assets and product images with long TTL and hashed filenames |

### 5.3 Backend Modules

#### Auth
- **Owns:** `users`, `refresh_tokens`
- **Does:** registration, login, password hashing (Argon2id), JWT access tokens, rotating refresh tokens, password reset, role checks (`customer`, `admin`).
- **Exposes:** `get_current_user`, `require_role(...)` dependencies; `AuthService.authenticate()`.
- **Does not:** manage profiles' commerce data (addresses belong to Orders/Account).

#### Catalog
- **Owns:** `categories`, `products`, `product_variants`, `product_images`
- **Does:** product and category reads/writes, variant pricing, slug management, image metadata, cache invalidation on change.
- **Emits:** `ProductCreated`, `ProductUpdated`, `ProductDeactivated` (consumed by Search).
- **Does not:** track stock (Inventory) or compute search ranking (Search).

#### Search
- **Owns:** the search index / `search_vector` maintenance
- **Does:** keyword queries, filters (category, price, rating), sorting, pagination, suggestions; rebuilds/upserts index entries on catalog events.
- **Does not:** serve as the source of truth. Detail pages and checkout always read Catalog.

#### Inventory
- **Owns:** `inventory`, `stock_reservations`
- **Does:** availability calculation (`on_hand - reserved`), **atomic reservation**, commit (convert reservation to decrement), release (cancel/expiry), admin stock adjustments.
- **Guarantees:** never oversells; all stock changes happen inside a transaction with row-level locking or an atomic conditional update.
- **Does not:** know about payments or orders beyond an `order_id` reference.

#### Cart
- **Owns:** `carts`, `cart_items` (guest carts in Redis)
- **Does:** add/update/remove lines, guest-to-user merge, re-price lines from Catalog on every read, soft-validate stock for UX.
- **Does not:** reserve stock (that happens at checkout) or trust client-supplied prices.

#### Orders
- **Owns:** `orders`, `order_items`, `order_status_history`, `addresses`
- **Does:** checkout orchestration (validate → reserve → create order), **order state machine** (`transition()` is the only way status changes), order history and detail, cancellations, snapshots of price/name/address.
- **Coordinates:** Inventory (reserve/commit/release), Payments (create intent), Notifications (events).
- **Does not:** talk to Stripe directly (Payments does).

#### Payments
- **Owns:** `payments`, `webhook_events`
- **Does:** create Stripe PaymentIntents with idempotency keys, verify and process **webhooks**, deduplicate events, refunds, reconciliation of stale pending payments.
- **Behind an interface:** `PaymentProvider` (Stripe adapter today; swappable).
- **Does not:** change order status directly. It reports outcomes to `OrderService`.

#### Reviews
- **Owns:** `reviews`
- **Does:** create/list reviews, enforce **verified-purchase** rule (via Orders), maintain `avg_rating` / `review_count` aggregates (via worker).

#### Notifications
- **Owns:** `notifications_log`
- **Does:** render templates and enqueue/send emails (order confirmed, shipped, refunded, password reset); log delivery results.
- **Behind an interface:** `EmailProvider` (SMTP/Resend).

#### Admin
- **Owns:** no tables (orchestration only)
- **Does:** back-office endpoints for products, stock, orders, refunds, dashboard aggregates; strict `admin` role guard and audit logging.

#### Core (shared kernel)
| Piece | Responsibility |
|---|---|
| `config` | Typed settings from environment variables |
| `db` | Engine/session management, transaction helpers |
| `security` | Hashing, JWT utilities, CSRF, cookie settings |
| `errors` | Domain exceptions mapped to the standard error envelope |
| `logging` | Structured logs, request-ID and user-ID context |
| `events` | Outbox writer, event types |
| `ratelimit` | Redis token-bucket helper |
| `deps` | Shared FastAPI dependencies (DB session, current user, pagination) |

### 5.4 Worker

| Component | Responsibility |
|---|---|
| **Queue consumers** | Execute email, indexing, aggregate-recompute jobs with retries and backoff |
| **Outbox dispatcher** | Poll `outbox` table, publish events to the queue, mark as processed (at-least-once delivery) |
| **Scheduler** | Cron-style tasks: release expired reservations (every minute), reconcile pending payments, purge expired tokens and carts |
| **Idempotency** | Every job must be safe to run twice |

### 5.5 Data Stores: Who Writes What

| Store | Written by | Read by | Notes |
|---|---|---|---|
| PostgreSQL | API, Worker (via module services) | API, Worker | Single source of truth |
| Redis | API, Worker | API, Worker | Cache, queue, counters, guest carts; safe to flush |
| Search index | Worker (Search module) | API (Search module) | Rebuildable from Postgres |
| Object storage | API (pre-signed uploads from admin) | Browser via CDN | Metadata lives in Postgres |

---

## 6. Communication Patterns

| From → To | Style | Protocol | Why |
|---|---|---|---|
| Browser → Web / API | Synchronous request/response | HTTPS, REST/JSON | Simple, cacheable, debuggable |
| Next.js server → API | Synchronous | HTTP (internal network) | SSR data loading |
| API module → API module | **In-process method call** via service interface | Function call | Monolith advantage: transactions and zero network cost |
| API → Worker | **Asynchronous** via queue + outbox events | Redis queue | Decouple side effects, survive failures |
| API → Stripe | Synchronous, idempotent | HTTPS | Create PaymentIntent |
| Stripe → API | **Asynchronous webhook** | HTTPS POST, signed | Authoritative payment result |
| Worker → Email provider | Asynchronous with retry | SMTP/HTTPS | Non-blocking user experience |

### 6.1 Sync vs Async Decision Rule
- **Sync** if the user is waiting on the result **and** it must be correct now (stock reservation, price validation, order creation).
- **Async** if it's a side effect or derived data (emails, search index, aggregates, cleanup).

---

## 7. Key Runtime Scenarios

### 7.1 Browse and Search (read path)

```mermaid
sequenceDiagram
    participant B as Browser
    participant W as Next.js
    participant A as API
    participant R as Redis
    participant P as PostgreSQL

    B->>W: GET /products/blue-shirt
    W->>A: GET /api/v1/products/blue-shirt
    A->>R: cache lookup
    alt cache hit
        R-->>A: product JSON
    else cache miss
        A->>P: query product + variants + images
        P-->>A: rows
        A->>R: store (TTL)
    end
    A-->>W: product JSON
    W-->>B: rendered HTML (ISR cached)
```

### 7.2 Checkout (write path, simplified)

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API (Orders)
    participant I as Inventory
    participant Pay as Payments
    participant DB as PostgreSQL
    participant S as Stripe
    participant Q as Queue/Worker

    B->>A: POST /checkout (Idempotency-Key)
    A->>DB: BEGIN
    A->>I: reserve(items)  %% row lock
    A->>DB: create order PENDING_PAYMENT
    A->>DB: write outbox(OrderCreated)
    A->>DB: COMMIT
    A->>Pay: create_intent(order)
    Pay->>S: PaymentIntent
    S-->>Pay: client_secret
    A-->>B: order_id + client_secret
    B->>S: confirm card (Stripe.js)
    S-->>A: webhook payment_intent.succeeded
    A->>Pay: verify + dedupe
    Pay->>A: OrderService.mark_paid()
    A->>DB: order PAID, commit stock, outbox(OrderPaid)
    Q-->>B: confirmation email
```

### 7.3 Failure Handling Matrix

| Failure | Detection | Behaviour / Recovery |
|---|---|---|
| User abandons payment | Reservation expires | Worker releases stock, marks order `EXPIRED` |
| Double-click / retry on checkout | `Idempotency-Key` | Same order returned; no duplicate |
| Webhook delivered twice | `webhook_events` unique event id | Second delivery is a no-op |
| Webhook delayed or lost | Reconciliation job | Worker polls Stripe for stale `PENDING_PAYMENT` and fixes state |
| Worker crashes mid-job | Queue ack/retry | Job re-delivered; handlers idempotent |
| API crashes after commit, before enqueue | Outbox table | Dispatcher publishes pending events on restart |
| Redis unavailable | Health check / exceptions | Reads fall back to Postgres; checkout still works (Redis not on the critical path for correctness) |
| Search index stale | Event lag | Catalog pages still correct; reindex job available |
| Stripe API down | Adapter timeout / circuit breaker | Checkout returns a retryable error; stock reservation expires safely |

---

## 8. Cross-Cutting Concerns

| Concern | Where it lives | Approach |
|---|---|---|
| **Authentication** | Auth module + `deps` | JWT access (15 min) + rotating refresh tokens in HttpOnly cookies |
| **Authorization** | Router guards | Role-based (`customer`, `admin`) plus ownership checks (a user can only see their own orders) |
| **Validation** | Router (Pydantic schemas) | Reject bad input at the edge; services assume typed, valid data |
| **Transactions** | Service layer | One transaction per use case; never across network calls to third parties |
| **Idempotency** | Orders, Payments, Worker | Keys on checkout and payment creation, unique webhook event ids, idempotent jobs |
| **Error handling** | `core.errors` | Domain exceptions → consistent error envelope with stable `code` values |
| **Logging** | `core.logging` | JSON logs, `request_id`, `user_id`, `order_id` correlation |
| **Metrics** | Middleware + custom | Latency histograms, error rate, checkout success rate, queue depth |
| **Rate limiting** | Proxy + Redis | Per-IP and per-user, strict on `/auth/*` and `/checkout` |
| **Configuration** | `core.config` | 12-factor env vars; secrets from a secret manager in cloud |
| **Caching** | Catalog, Search | Cache-aside with explicit invalidation + short TTL safety net |
| **Audit** | Orders, Admin | `order_status_history`, admin action log |

---

## 9. Deployment Architecture

```mermaid
flowchart TB
    subgraph Internet
        U[Users]
        ST[Stripe]
    end

    subgraph Vercel / Edge
        FEH[Next.js Web]
        CDNN[CDN]
    end

    subgraph Cloud Host: VM / Fly.io / Railway
        PX[Reverse Proxy]
        API1[API replica 1]
        API2[API replica 2]
        WK[Worker]
        PGH[(Postgres managed)]
        RDH[(Redis managed)]
    end

    S3H[(S3 / R2 bucket)]
    SEN[Sentry]

    U --> CDNN --> FEH
    U --> PX
    ST --> PX
    PX --> API1 & API2
    FEH --> PX
    API1 & API2 --> PGH
    API1 & API2 --> RDH
    WK --> PGH
    WK --> RDH
    API1 & API2 --> S3H
    API1 & API2 & WK --> SEN
```

| Environment | Topology |
|---|---|
| **Local** | `docker-compose`: web, api, worker, postgres, redis, minio, mailpit |
| **Staging / Demo** | Single small host (or PaaS) with managed Postgres and Redis; 1 API + 1 worker |
| **Scale-out story** | N API replicas behind a load balancer, worker per queue, Postgres read replica, search on its own node |

**Network rules (principle of least exposure):** only the proxy and CDN are public; Postgres, Redis, and the worker accept traffic only from the private network.

---

## 10. Architectural Boundaries and Rules (Cheat Sheet)

1. A module's tables are touched **only** by that module's repository.
2. Cross-module calls go through **service interfaces**, never repositories.
3. No circular dependencies between modules. Use events where a reverse notification is needed.
4. **Routers contain no business logic.** Services contain no HTTP concepts.
5. Prices, totals, and stock are decided **server-side**.
6. Order status changes only through `OrderService.transition()`.
7. Payment status comes only from **verified webhooks** (or reconciliation).
8. Side effects (email, indexing) go through the **outbox + worker**.
9. Third-party SDKs appear only inside **adapters**.
10. Anything in Redis or the search index must be **rebuildable** from Postgres.

---

## 11. Evolution Path (Extraction Seams)

Because of the module and event boundaries, these can be split out later without a rewrite:

| Candidate service | Seam already in place | Trigger to extract |
|---|---|---|
| **Search** | Consumes Catalog events; own read API | Index size/latency needs independent scaling |
| **Payments** | `PaymentProvider` interface + webhook intake | Compliance isolation or separate team |
| **Inventory** | Reserve/commit/release API | Flash-sale load, need for a dedicated hot path |
| **Notifications** | Fully event-driven via worker | Multiple channels (SMS, push) |
| **Recommendations / AI search** *(optional Phase 8)* | Reads catalog + order events | Needs separate runtime (embeddings, GPUs) |

---

## 12. Glossary

| Term | Meaning |
|---|---|
| **Modular monolith** | One deployable app with strongly separated internal modules |
| **Outbox pattern** | Write events to a DB table in the same transaction as the change, then publish asynchronously, ensuring no lost events |
| **Idempotency key** | Client-supplied token making a repeated request produce the same result once |
| **Reservation** | A temporary hold on stock before payment is confirmed |
| **Adapter** | A thin wrapper isolating a third-party dependency behind our own interface |
| **ISR** | Incremental Static Regeneration: pre-rendered pages refreshed on demand or on a timer |
