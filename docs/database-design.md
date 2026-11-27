# Database Design: Tables, Relationships and Indexes

**Project:** E-Commerce Platform (POC) · **Database:** PostgreSQL 16
**Companion docs:** `ecommerce-system-design.md`, `architecture.md`
**Scope:** Complete relational schema: conventions, enums, every table with columns and constraints, relationships, indexes (with the query each one serves), key SQL patterns, and migration order.

---

## 1. Conventions

| Topic | Convention |
|---|---|
| Naming | `snake_case`; tables plural (`orders`); FK columns `<singular>_id`; indexes `idx_<table>_<cols>`; unique `uq_<table>_<cols>`; checks `ck_<table>_<rule>` |
| Primary keys | `uuid` (v7 preferred for index locality; `gen_random_uuid()` is fine for the POC) |
| Money | `integer` **cents** (`*_cents`) + `currency char(3)` (ISO-4217). Never floats |
| Timestamps | `timestamptz`, stored in UTC. `created_at` on all tables, `updated_at` on mutable ones |
| Strings | `text` (with `CHECK` for length where it matters); `citext` for emails |
| Flexible data | `jsonb` for variant options, product attributes, address snapshots, event payloads |
| Deletion | **Soft delete** on catalog data (`is_active` / `deleted_at`). Orders are never deleted |
| Ownership | Each table belongs to exactly one module (see section 4). Cross-module access goes through services, not SQL joins in application code *(read-only reporting joins are allowed)* |
| FKs | Real FOREIGN KEY constraints everywhere; `ON DELETE RESTRICT` by default, `CASCADE` only for pure child rows |

### Required extensions
```sql
CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS citext;     -- case-insensitive email
CREATE EXTENSION IF NOT EXISTS pg_trgm;    -- typo-tolerant search
```

---

## 2. Entity-Relationship Overview

### 2.1 Core commerce

```mermaid
erDiagram
    USERS ||--o{ ADDRESSES : has
    USERS ||--o{ REFRESH_TOKENS : has
    USERS ||--o{ PASSWORD_RESET_TOKENS : requests
    USERS ||--o| CARTS : owns
    USERS ||--o{ ORDERS : places
    USERS ||--o{ REVIEWS : writes

    CATEGORIES ||--o{ CATEGORIES : parent_of
    CATEGORIES ||--o{ PRODUCTS : contains
    PRODUCTS ||--o{ PRODUCT_VARIANTS : has
    PRODUCTS ||--o{ PRODUCT_IMAGES : has
    PRODUCTS ||--o{ REVIEWS : receives
    PRODUCT_VARIANTS ||--|| INVENTORY : tracked_by
    PRODUCT_VARIANTS ||--o{ CART_ITEMS : added_as
    PRODUCT_VARIANTS ||--o{ ORDER_ITEMS : purchased_as
    PRODUCT_VARIANTS ||--o{ STOCK_RESERVATIONS : reserved_in

    CARTS ||--o{ CART_ITEMS : contains

    ORDERS ||--o{ ORDER_ITEMS : contains
    ORDERS ||--o{ ORDER_STATUS_HISTORY : logs
    ORDERS ||--o{ PAYMENTS : paid_by
    ORDERS ||--o{ STOCK_RESERVATIONS : holds
    ORDERS ||--o{ SHIPMENTS : fulfilled_by
    PAYMENTS ||--o{ REFUNDS : refunded_by
```

### 2.2 Platform / infrastructure tables

```mermaid
erDiagram
    USERS ||--o{ ADMIN_AUDIT_LOG : performs
    ORDERS ||--o{ NOTIFICATIONS_LOG : triggers
    PAYMENTS ||--o{ WEBHOOK_EVENTS : "updated by (logical)"

    OUTBOX {
        bigint id PK
        text aggregate_type
        uuid aggregate_id
        text event_type
        jsonb payload
        timestamptz processed_at
    }
    IDEMPOTENCY_KEYS {
        uuid id PK
        text key
        uuid user_id
        text request_hash
        jsonb response_body
    }
    WEBHOOK_EVENTS {
        uuid id PK
        text provider
        text provider_event_id UK
        text event_type
        timestamptz processed_at
    }
```

### 2.3 Relationship summary

| Parent | Child | Cardinality | On delete | Notes |
|---|---|---|---|---|
| users | addresses | 1 : N | CASCADE | Saved address book |
| users | refresh_tokens | 1 : N | CASCADE | Rotating tokens |
| users | carts | 1 : 0..1 | CASCADE | One active cart per user |
| users | orders | 1 : N | RESTRICT | Orders must outlive account changes |
| users | reviews | 1 : N | SET NULL | Keep review text if user is anonymised |
| categories | categories | 1 : N (self) | RESTRICT | Tree via `parent_id` |
| categories | products | 1 : N | RESTRICT | |
| products | product_variants | 1 : N | RESTRICT | At least one variant per product |
| products | product_images | 1 : N | CASCADE | |
| product_variants | inventory | 1 : 1 | CASCADE | Same PK as variant |
| carts | cart_items | 1 : N | CASCADE | |
| orders | order_items | 1 : N | RESTRICT | Snapshots preserved |
| orders | order_status_history | 1 : N | RESTRICT | Append-only |
| orders | payments | 1 : N | RESTRICT | Retries create new payment rows |
| payments | refunds | 1 : N | RESTRICT | Partial refunds supported |
| orders | stock_reservations | 1 : N | CASCADE | Released/consumed with the order |
| orders | shipments | 1 : N | RESTRICT | Split shipments possible |

---

## 3. Enumerated Types

```sql
CREATE TYPE user_role AS ENUM ('customer', 'admin');

CREATE TYPE order_status AS ENUM (
  'pending_payment', 'paid', 'processing', 'shipped', 'delivered',
  'cancelled', 'expired', 'refund_requested', 'refunded'
);

CREATE TYPE payment_status AS ENUM (
  'requires_payment_method', 'processing', 'succeeded', 'failed', 'cancelled', 'refunded', 'partially_refunded'
);

CREATE TYPE refund_status AS ENUM ('pending', 'succeeded', 'failed');

CREATE TYPE reservation_status AS ENUM ('active', 'committed', 'released', 'expired');

CREATE TYPE shipment_status AS ENUM ('preparing', 'shipped', 'delivered', 'returned');

CREATE TYPE address_type AS ENUM ('shipping', 'billing');
```

> **Why enums:** they give cheap, self-documenting constraints. If statuses change often, swap to `text + CHECK` to avoid `ALTER TYPE` friction.

---

## 4. Table Ownership by Module

| Module | Tables |
|---|---|
| **Auth** | `users`, `refresh_tokens`, `password_reset_tokens` |
| **Catalog** | `categories`, `products`, `product_variants`, `product_images` |
| **Inventory** | `inventory`, `stock_reservations` |
| **Cart** | `carts`, `cart_items` |
| **Orders** | `orders`, `order_items`, `order_status_history`, `addresses`, `shipments` |
| **Payments** | `payments`, `refunds`, `webhook_events` |
| **Reviews** | `reviews` |
| **Notifications** | `notifications_log` |
| **Core** | `outbox`, `idempotency_keys`, `admin_audit_log` |

---

## 5. Table Definitions

> Legend: **PK** primary key · **FK** foreign key · **UQ** unique · **NN** not null · **CK** check

### 5.1 Auth

#### `users`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK, default `gen_random_uuid()` | |
| email | citext | NN, UQ | Case-insensitive login |
| password_hash | text | NN | Argon2id |
| full_name | text | NN | |
| phone | text | | |
| role | user_role | NN, default `'customer'` | |
| is_active | boolean | NN, default `true` | Disable instead of delete |
| email_verified_at | timestamptz | | Null = unverified |
| last_login_at | timestamptz | | |
| created_at | timestamptz | NN, default `now()` | |
| updated_at | timestamptz | NN, default `now()` | |

#### `refresh_tokens`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| user_id | uuid | NN, FK → users(id) CASCADE | |
| token_hash | text | NN, UQ | Store **hash only** |
| family_id | uuid | NN | Rotation family; reuse of a revoked token revokes the family |
| expires_at | timestamptz | NN | |
| revoked_at | timestamptz | | |
| replaced_by_id | uuid | FK → refresh_tokens(id) | Rotation chain |
| user_agent | text | | |
| ip_address | inet | | |
| created_at | timestamptz | NN, default `now()` | |

#### `password_reset_tokens`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| user_id | uuid | NN, FK → users(id) CASCADE | |
| token_hash | text | NN, UQ | |
| expires_at | timestamptz | NN | Short TTL (e.g., 30 min) |
| used_at | timestamptz | | Single use |
| created_at | timestamptz | NN, default `now()` | |

---

### 5.2 Catalog

#### `categories`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| parent_id | uuid | FK → categories(id) RESTRICT | Null = top level |
| name | text | NN | |
| slug | text | NN, UQ | URL key |
| description | text | | |
| sort_order | integer | NN, default 0 | |
| is_active | boolean | NN, default `true` | |
| created_at / updated_at | timestamptz | NN | |

CK: `parent_id <> id`.
Hierarchy depth is small (≤ 3), so `parent_id` + recursive CTE is sufficient (no need for closure tables).

#### `products`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| category_id | uuid | NN, FK → categories(id) RESTRICT | |
| name | text | NN | |
| slug | text | NN, UQ | |
| brand | text | | |
| description | text | | |
| attributes | jsonb | NN, default `'{}'` | Non-variant specs (material, origin…) |
| is_active | boolean | NN, default `true` | Soft delete / unpublish |
| avg_rating | numeric(3,2) | NN, default 0, CK 0..5 | Denormalised (worker-maintained) |
| review_count | integer | NN, default 0 | Denormalised |
| search_vector | tsvector | | Generated/maintained, see 7.1 |
| created_at / updated_at | timestamptz | NN | |

#### `product_variants`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| product_id | uuid | NN, FK → products(id) RESTRICT | |
| sku | text | NN, UQ | |
| name | text | | e.g., "Blue / M" |
| options | jsonb | NN, default `'{}'` | `{"color":"blue","size":"M"}` |
| price_cents | integer | NN, CK `>= 0` | Current price |
| compare_at_price_cents | integer | CK `>= price_cents` | Strike-through price |
| currency | char(3) | NN, default `'INR'` | |
| weight_grams | integer | CK `>= 0` | For shipping rules |
| is_active | boolean | NN, default `true` | |
| created_at / updated_at | timestamptz | NN | |

Every product has **at least one** variant (single-SKU products have one "default" variant). Price and stock always live at variant level, which keeps cart and order logic uniform.

#### `product_images`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| product_id | uuid | NN, FK → products(id) CASCADE | |
| variant_id | uuid | FK → product_variants(id) SET NULL | Optional variant-specific image |
| storage_key | text | NN | Object-storage key (not a full URL) |
| alt_text | text | | |
| sort_order | integer | NN, default 0 | |
| is_primary | boolean | NN, default `false` | |
| created_at | timestamptz | NN | |

---

### 5.3 Inventory

#### `inventory`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| variant_id | uuid | PK, FK → product_variants(id) CASCADE | 1:1 with variant |
| on_hand | integer | NN, CK `>= 0` | Physical stock |
| reserved | integer | NN, default 0, CK `>= 0` | Held by active reservations |
| low_stock_threshold | integer | NN, default 5 | Admin alerts |
| updated_at | timestamptz | NN | |

CK: `reserved <= on_hand` (ck_inventory_reserved_lte_on_hand) is the database-level guard against overselling.
**Available = `on_hand - reserved`.**

#### `stock_reservations`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| order_id | uuid | NN, FK → orders(id) CASCADE | |
| variant_id | uuid | NN, FK → product_variants(id) RESTRICT | |
| quantity | integer | NN, CK `> 0` | |
| status | reservation_status | NN, default `'active'` | |
| expires_at | timestamptz | NN | Typically `now() + 15 min` |
| created_at | timestamptz | NN | |
| resolved_at | timestamptz | | When committed/released/expired |

UQ: `(order_id, variant_id)`, one reservation row per line.

---

### 5.4 Cart

#### `carts`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| user_id | uuid | NN, UQ, FK → users(id) CASCADE | One persistent cart per user |
| created_at / updated_at | timestamptz | NN | |

> **Guest carts** live in Redis (30-day TTL) and are merged into this table on login.

#### `cart_items`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| cart_id | uuid | NN, FK → carts(id) CASCADE | |
| variant_id | uuid | NN, FK → product_variants(id) CASCADE | |
| quantity | integer | NN, CK `BETWEEN 1 AND 99` | |
| added_at | timestamptz | NN | |
| updated_at | timestamptz | NN | |

UQ: `(cart_id, variant_id)`. Adding the same variant increments quantity (upsert).
No price column. Prices are always re-read from `product_variants`.

---

### 5.5 Orders

#### `addresses`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| user_id | uuid | NN, FK → users(id) CASCADE | |
| type | address_type | NN, default `'shipping'` | |
| full_name | text | NN | |
| phone | text | NN | |
| line1 | text | NN | |
| line2 | text | | |
| city | text | NN | |
| state | text | NN | |
| postal_code | text | NN | |
| country | char(2) | NN | ISO-3166 alpha-2 |
| is_default | boolean | NN, default `false` | |
| created_at / updated_at | timestamptz | NN | |

Partial unique index ensures a single default per user and type (section 6).

#### `orders`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| order_number | text | NN, UQ | Human-friendly, e.g. `ORD-2026-000123` (from a sequence) |
| user_id | uuid | NN, FK → users(id) RESTRICT | |
| status | order_status | NN, default `'pending_payment'` | Changed only via `OrderService.transition()` |
| currency | char(3) | NN | |
| subtotal_cents | integer | NN, CK `>= 0` | |
| discount_cents | integer | NN, default 0 | |
| shipping_cents | integer | NN, default 0 | |
| tax_cents | integer | NN, default 0 | |
| total_cents | integer | NN, CK `>= 0` | |
| shipping_address | jsonb | NN | **Snapshot** at purchase time |
| billing_address | jsonb | | Snapshot |
| customer_email | citext | NN | Snapshot (for receipts) |
| placed_at | timestamptz | | Set when moved to `paid` |
| cancelled_at | timestamptz | | |
| created_at / updated_at | timestamptz | NN | |

CK: `total_cents = subtotal_cents - discount_cents + shipping_cents + tax_cents` (ck_orders_total_math).

#### `order_items`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| order_id | uuid | NN, FK → orders(id) RESTRICT | |
| variant_id | uuid | NN, FK → product_variants(id) RESTRICT | Reference only; do not rely on it for display |
| product_name | text | NN | **Snapshot** |
| variant_name | text | | Snapshot |
| sku | text | NN | Snapshot |
| unit_price_cents | integer | NN, CK `>= 0` | **Snapshot** |
| quantity | integer | NN, CK `> 0` | |
| line_total_cents | integer | NN | `unit_price_cents * quantity` |

#### `order_status_history` *(append-only)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | bigint | PK, identity | |
| order_id | uuid | NN, FK → orders(id) RESTRICT | |
| from_status | order_status | | Null for the initial row |
| to_status | order_status | NN | |
| changed_by | uuid | FK → users(id) SET NULL | Null = system/webhook |
| reason | text | | e.g., "payment_succeeded", "reservation_expired" |
| created_at | timestamptz | NN | |

#### `shipments`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| order_id | uuid | NN, FK → orders(id) RESTRICT | |
| carrier | text | | |
| tracking_number | text | | |
| status | shipment_status | NN, default `'preparing'` | |
| shipped_at | timestamptz | | |
| delivered_at | timestamptz | | |
| created_at / updated_at | timestamptz | NN | |

---

### 5.6 Payments

#### `payments`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| order_id | uuid | NN, FK → orders(id) RESTRICT | A new row per payment attempt |
| provider | text | NN, default `'stripe'` | |
| provider_payment_id | text | NN, UQ | Stripe PaymentIntent id |
| status | payment_status | NN | Driven by webhooks |
| amount_cents | integer | NN, CK `> 0` | Must equal the order total at creation |
| currency | char(3) | NN | |
| idempotency_key | text | NN, UQ | Sent to Stripe on create |
| failure_code | text | | |
| failure_message | text | | |
| paid_at | timestamptz | | |
| created_at / updated_at | timestamptz | NN | |

> Never stored: card numbers, CVC, or full card details. Optionally `card_brand` / `card_last4` for display (from Stripe's response).

#### `refunds`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| payment_id | uuid | NN, FK → payments(id) RESTRICT | |
| provider_refund_id | text | UQ | |
| amount_cents | integer | NN, CK `> 0` | Sum of refunds ≤ payment amount (enforced in service, inside a locked transaction) |
| reason | text | | |
| status | refund_status | NN, default `'pending'` | |
| requested_by | uuid | FK → users(id) SET NULL | |
| created_at / updated_at | timestamptz | NN | |

#### `webhook_events` *(deduplication and audit)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| provider | text | NN | |
| provider_event_id | text | NN | |
| event_type | text | NN | e.g. `payment_intent.succeeded` |
| payload | jsonb | NN | Raw event for debugging/replay |
| received_at | timestamptz | NN, default `now()` | |
| processed_at | timestamptz | | Null = not yet processed |
| error | text | | Last processing error |

UQ: `(provider, provider_event_id)`. Inserting with `ON CONFLICT DO NOTHING` is the dedupe mechanism.

---

### 5.7 Reviews

#### `reviews`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| product_id | uuid | NN, FK → products(id) CASCADE | |
| user_id | uuid | FK → users(id) SET NULL | |
| order_item_id | uuid | FK → order_items(id) SET NULL | Proof of purchase (verified badge) |
| rating | smallint | NN, CK `BETWEEN 1 AND 5` | |
| title | text | | |
| body | text | | |
| is_visible | boolean | NN, default `true` | Moderation |
| created_at / updated_at | timestamptz | NN | |

UQ: `(user_id, product_id)`, one review per user per product.

---

### 5.8 Notifications and Platform Tables

#### `notifications_log`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| user_id | uuid | FK → users(id) SET NULL | |
| order_id | uuid | FK → orders(id) SET NULL | |
| channel | text | NN, default `'email'` | |
| template | text | NN | e.g. `order_confirmed` |
| recipient | text | NN | |
| status | text | NN | `queued` / `sent` / `failed` |
| provider_message_id | text | | |
| error | text | | |
| created_at | timestamptz | NN | |
| sent_at | timestamptz | | |

#### `outbox` *(transactional outbox)*
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | bigint | PK, identity | Ordering = id |
| aggregate_type | text | NN | `order`, `product`, … |
| aggregate_id | uuid | NN | |
| event_type | text | NN | `OrderPaid`, `ProductUpdated`, … |
| payload | jsonb | NN | |
| created_at | timestamptz | NN | |
| processed_at | timestamptz | | Null = pending |
| attempts | integer | NN, default 0 | |
| last_error | text | | |

Written in the **same transaction** as the business change; the worker polls pending rows with `FOR UPDATE SKIP LOCKED`.

#### `idempotency_keys`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| key | text | NN | From the `Idempotency-Key` header |
| user_id | uuid | NN, FK → users(id) CASCADE | Scope keys per user |
| endpoint | text | NN | e.g. `POST /checkout` |
| request_hash | text | NN | Detects same key with a different body (→ 422) |
| response_status | integer | | Stored once finished |
| response_body | jsonb | | Replayed on retry |
| locked_at | timestamptz | | In-flight marker |
| created_at | timestamptz | NN | |
| expires_at | timestamptz | NN | e.g. 24 h |

UQ: `(user_id, endpoint, key)`.

#### `admin_audit_log`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | bigint | PK, identity | |
| actor_id | uuid | FK → users(id) SET NULL | |
| action | text | NN | `product.update`, `order.refund`, … |
| entity_type | text | NN | |
| entity_id | uuid | | |
| diff | jsonb | | before/after |
| ip_address | inet | | |
| created_at | timestamptz | NN | |

---

## 6. Index Catalogue

Each index exists for a specific query. PKs and `UNIQUE` constraints already create indexes and are not repeated except where relevant.

### 6.1 Auth
| Index | Definition | Serves |
|---|---|---|
| `uq_users_email` | UNIQUE (email) *(citext)* | Login lookup, duplicate prevention |
| `idx_refresh_tokens_user` | (user_id) WHERE revoked_at IS NULL | List/revoke a user's active sessions |
| `idx_refresh_tokens_family` | (family_id) | Revoke whole family on token reuse |
| `idx_refresh_tokens_expires` | (expires_at) | Daily cleanup job |
| `idx_pwd_reset_user` | (user_id) | Invalidate older reset tokens |

### 6.2 Catalog
| Index | Definition | Serves |
|---|---|---|
| `uq_categories_slug` | UNIQUE (slug) | Category page by slug |
| `idx_categories_parent` | (parent_id, sort_order) | Build category tree / children |
| `uq_products_slug` | UNIQUE (slug) | Product page by slug |
| `idx_products_category_active` | (category_id, created_at DESC) WHERE is_active | Category listing, newest first |
| `idx_products_search_gin` | GIN (search_vector) | Full-text search |
| `idx_products_name_trgm` | GIN (name gin_trgm_ops) | Typo-tolerant / `ILIKE` search, suggestions |
| `idx_products_attributes_gin` | GIN (attributes jsonb_path_ops) | Attribute filters (`attributes @> '{"brand":"x"}'`) |
| `idx_products_rating` | (avg_rating DESC) WHERE is_active | "Top rated" sort |
| `uq_variants_sku` | UNIQUE (sku) | SKU lookup (admin, import) |
| `idx_variants_product` | (product_id) WHERE is_active | Load variants for a product |
| `idx_variants_price` | (price_cents) | Price-range filters and sort |
| `idx_images_product` | (product_id, sort_order) | Gallery in order |
| `uq_images_primary` | UNIQUE (product_id) WHERE is_primary | One primary image per product |

### 6.3 Inventory
| Index | Definition | Serves |
|---|---|---|
| `inventory_pkey` | (variant_id) | Row-lock target during reservation |
| `idx_inventory_low_stock` | (variant_id) WHERE on_hand - reserved <= low_stock_threshold | Admin low-stock dashboard |
| `idx_reservations_expiry` | (expires_at) WHERE status = 'active' | **Worker: find expired reservations every minute** |
| `idx_reservations_order` | (order_id) | Commit/release all lines of an order |
| `idx_reservations_variant` | (variant_id) WHERE status = 'active' | Reconcile `inventory.reserved` |

### 6.4 Cart
| Index | Definition | Serves |
|---|---|---|
| `uq_carts_user` | UNIQUE (user_id) | Fetch a user's cart |
| `uq_cart_items_cart_variant` | UNIQUE (cart_id, variant_id) | Upsert line / prevent duplicates (also covers `cart_id` lookups) |
| `idx_cart_items_variant` | (variant_id) | Find carts affected when a variant is deactivated |

### 6.5 Orders
| Index | Definition | Serves |
|---|---|---|
| `uq_orders_number` | UNIQUE (order_number) | Look up by order number / customer support |
| `idx_orders_user_created` | (user_id, created_at DESC) | **"My orders" page** |
| `idx_orders_status_created` | (status, created_at DESC) | Admin order queue filtered by status |
| `idx_orders_pending` | (created_at) WHERE status = 'pending_payment' | Reconciliation of stale pending orders |
| `idx_order_items_order` | (order_id) | Load lines for an order |
| `idx_order_items_variant` | (variant_id) | Sales per variant (reports), verified-purchase checks |
| `idx_order_history_order` | (order_id, created_at) | Status timeline |
| `idx_addresses_user` | (user_id) | Address book |
| `uq_addresses_default` | UNIQUE (user_id, type) WHERE is_default | Only one default per type |
| `idx_shipments_order` | (order_id) | Shipments of an order |
| `idx_shipments_tracking` | (tracking_number) WHERE tracking_number IS NOT NULL | Tracking lookup |

### 6.5.1 Orders reporting (admin dashboard)
| Index | Definition | Serves |
|---|---|---|
| `idx_orders_placed_at` | (placed_at) WHERE placed_at IS NOT NULL | Revenue/orders by day or month |

### 6.6 Payments
| Index | Definition | Serves |
|---|---|---|
| `uq_payments_provider_id` | UNIQUE (provider_payment_id) | **Webhook: map Stripe intent → payment** |
| `uq_payments_idempotency` | UNIQUE (idempotency_key) | Prevent duplicate intents |
| `idx_payments_order` | (order_id, created_at DESC) | Latest payment for an order |
| `idx_payments_stale` | (created_at) WHERE status IN ('requires_payment_method','processing') | Reconciliation job |
| `idx_refunds_payment` | (payment_id) | Refund total check |
| `uq_refunds_provider` | UNIQUE (provider_refund_id) WHERE provider_refund_id IS NOT NULL | Webhook dedupe |
| `uq_webhook_events_provider_event` | UNIQUE (provider, provider_event_id) | **Webhook idempotency** |
| `idx_webhook_events_unprocessed` | (received_at) WHERE processed_at IS NULL | Retry unprocessed/failed events |

### 6.7 Reviews
| Index | Definition | Serves |
|---|---|---|
| `uq_reviews_user_product` | UNIQUE (user_id, product_id) | One review per user per product |
| `idx_reviews_product_created` | (product_id, created_at DESC) WHERE is_visible | Product review list |
| `idx_reviews_product_rating` | (product_id, rating) | Rating distribution / aggregates |

### 6.8 Platform
| Index | Definition | Serves |
|---|---|---|
| `idx_outbox_pending` | (id) WHERE processed_at IS NULL | **Dispatcher polling** (`SKIP LOCKED`) |
| `idx_outbox_processed` | (processed_at) WHERE processed_at IS NOT NULL | Retention cleanup |
| `uq_idempotency_scope` | UNIQUE (user_id, endpoint, key) | Idempotent replay |
| `idx_idempotency_expires` | (expires_at) | Cleanup job |
| `idx_notifications_order` | (order_id) | Email history of an order |
| `idx_notifications_status` | (created_at) WHERE status = 'failed' | Retry failed sends |
| `idx_audit_entity` | (entity_type, entity_id, created_at DESC) | "Who changed this?" |
| `idx_audit_actor` | (actor_id, created_at DESC) | Admin activity review |

### 6.9 Index Design Notes
- **Partial indexes** (`WHERE ...`) keep hot queue-like lookups (pending outbox, active reservations, stale payments) tiny.
- **Composite order matters:** equality columns first, then the range/sort column (e.g. `user_id, created_at DESC`).
- **Every FK column that is queried** has an index (Postgres doesn't create them automatically).
- Resist adding speculative indexes. Each index costs write time and storage. Add new ones only when `EXPLAIN ANALYZE` shows a need.

---

## 7. Special Implementations

### 7.1 Full-text search vector
```sql
ALTER TABLE products ADD COLUMN search_vector tsvector
  GENERATED ALWAYS AS (
    setweight(to_tsvector('english', coalesce(name, '')),  'A') ||
    setweight(to_tsvector('english', coalesce(brand, '')), 'B') ||
    setweight(to_tsvector('english', coalesce(description, '')), 'C')
  ) STORED;

CREATE INDEX idx_products_search_gin ON products USING GIN (search_vector);
CREATE INDEX idx_products_name_trgm ON products USING GIN (name gin_trgm_ops);
```
Category names are added at query time (join) or via a trigger-maintained column if category-aware ranking is required.

### 7.2 `updated_at` trigger (shared)
```sql
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN NEW.updated_at = now(); RETURN NEW; END; $$ LANGUAGE plpgsql;

-- applied per table:
CREATE TRIGGER trg_users_updated BEFORE UPDATE ON users
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
```

### 7.3 Order number
```sql
CREATE SEQUENCE order_number_seq START 1000;
-- generated in the service: 'ORD-' || to_char(now(),'YYYY') || '-' || lpad(nextval('order_number_seq')::text, 6, '0')
```

### 7.4 Database-level safety nets
| Rule | Mechanism |
|---|---|
| Stock never negative / oversold | `CHECK (on_hand >= 0 AND reserved >= 0 AND reserved <= on_hand)` |
| Order totals consistent | `CHECK (total_cents = subtotal_cents - discount_cents + shipping_cents + tax_cents)` |
| One default address | Partial unique index |
| Webhook processed once | `UNIQUE (provider, provider_event_id)` |
| One review per user per product | `UNIQUE (user_id, product_id)` |
| Order history immutable | Revoke `UPDATE`/`DELETE` on `order_status_history` from the app role (or a trigger that raises) |

---

## 8. Key SQL Patterns

### 8.1 Reserve stock atomically (checkout)
```sql
-- Option A (preferred for the POC): atomic conditional update, no explicit lock needed
UPDATE inventory
SET    reserved   = reserved + :qty,
       updated_at = now()
WHERE  variant_id = :variant_id
  AND  on_hand - reserved >= :qty;
-- rows affected = 0  →  insufficient stock → rollback the whole checkout

-- Option B: explicit pessimistic lock
SELECT on_hand, reserved FROM inventory WHERE variant_id = :variant_id FOR UPDATE;
```
> When locking multiple variants, **always lock in sorted `variant_id` order** to avoid deadlocks.

### 8.2 Commit reservation after payment succeeds
```sql
UPDATE inventory SET on_hand = on_hand - :qty, reserved = reserved - :qty WHERE variant_id = :variant_id;
UPDATE stock_reservations SET status = 'committed', resolved_at = now() WHERE order_id = :order_id AND status = 'active';
```

### 8.3 Release expired reservations (worker, every minute)
```sql
WITH expired AS (
  SELECT id, variant_id, quantity, order_id
  FROM   stock_reservations
  WHERE  status = 'active' AND expires_at < now()
  FOR UPDATE SKIP LOCKED
  LIMIT  200
), released AS (
  UPDATE stock_reservations r
  SET    status = 'expired', resolved_at = now()
  FROM   expired e WHERE r.id = e.id
  RETURNING r.variant_id, r.quantity
)
UPDATE inventory i
SET    reserved = i.reserved - s.qty
FROM  (SELECT variant_id, sum(quantity) AS qty FROM released GROUP BY variant_id) s
WHERE  i.variant_id = s.variant_id;
-- then transition the related orders pending_payment → expired via OrderService
```

### 8.4 Webhook idempotency
```sql
INSERT INTO webhook_events (id, provider, provider_event_id, event_type, payload)
VALUES (gen_random_uuid(), 'stripe', :event_id, :type, :payload)
ON CONFLICT (provider, provider_event_id) DO NOTHING
RETURNING id;
-- no row returned  →  duplicate delivery → return 200, do nothing
```

### 8.5 Outbox dispatcher
```sql
SELECT id, event_type, payload
FROM   outbox
WHERE  processed_at IS NULL
ORDER  BY id
LIMIT  100
FOR UPDATE SKIP LOCKED;
-- publish → UPDATE outbox SET processed_at = now() WHERE id = ANY(:ids)
```

### 8.6 Cart upsert
```sql
INSERT INTO cart_items (id, cart_id, variant_id, quantity)
VALUES (gen_random_uuid(), :cart_id, :variant_id, :qty)
ON CONFLICT (cart_id, variant_id)
DO UPDATE SET quantity = LEAST(cart_items.quantity + EXCLUDED.quantity, 99), updated_at = now();
```

### 8.7 Product search (ranked, filtered, paginated)
```sql
SELECT p.id, p.name, p.slug, p.avg_rating,
       min(v.price_cents) AS price_from,
       ts_rank(p.search_vector, q) AS rank
FROM   products p
JOIN   product_variants v ON v.product_id = p.id AND v.is_active
, websearch_to_tsquery('english', :q) AS q
WHERE  p.is_active
  AND  p.search_vector @@ q
  AND  (:category_id IS NULL OR p.category_id = :category_id)
GROUP  BY p.id, q
HAVING min(v.price_cents) BETWEEN :min_price AND :max_price
ORDER  BY rank DESC, p.id
LIMIT  :limit;
```
Use **keyset pagination** (`WHERE (rank, id) < (:last_rank, :last_id)`) instead of `OFFSET` for deep pages.

### 8.8 Verified-purchase check for reviews
```sql
SELECT oi.id
FROM   order_items oi
JOIN   orders o           ON o.id = oi.order_id
JOIN   product_variants v ON v.id = oi.variant_id
WHERE  o.user_id = :user_id
  AND  v.product_id = :product_id
  AND  o.status IN ('paid','processing','shipped','delivered')
LIMIT  1;
```

---

## 9. Query to Index Map (sanity check)

| Use case | Main query shape | Index used |
|---|---|---|
| Product page | `products WHERE slug = ?` + variants + images | `uq_products_slug`, `idx_variants_product`, `idx_images_product` |
| Category listing | `products WHERE category_id = ? AND is_active ORDER BY created_at DESC` | `idx_products_category_active` |
| Search | `search_vector @@ tsquery` | `idx_products_search_gin` |
| Suggest / typo | `name % ?` or `ILIKE` | `idx_products_name_trgm` |
| Cart load | `cart_items WHERE cart_id = ?` | `uq_cart_items_cart_variant` |
| Checkout reserve | `inventory WHERE variant_id = ?` | `inventory_pkey` |
| My orders | `orders WHERE user_id = ? ORDER BY created_at DESC` | `idx_orders_user_created` |
| Order timeline | `order_status_history WHERE order_id = ?` | `idx_order_history_order` |
| Stripe webhook | `payments WHERE provider_payment_id = ?` | `uq_payments_provider_id` |
| Expiry job | `stock_reservations WHERE status='active' AND expires_at < now()` | `idx_reservations_expiry` |
| Outbox poll | `outbox WHERE processed_at IS NULL` | `idx_outbox_pending` |
| Admin order queue | `orders WHERE status = ? ORDER BY created_at DESC` | `idx_orders_status_created` |
| Review list | `reviews WHERE product_id = ? AND is_visible` | `idx_reviews_product_created` |

---

## 10. Transactions and Isolation

| Use case | Isolation | Notes |
|---|---|---|
| Most reads | `READ COMMITTED` (default) | |
| **Checkout** (reserve + create order + outbox) | `READ COMMITTED` + atomic conditional update (or `FOR UPDATE`) | One transaction; no external calls inside it |
| Mark paid (webhook) | `READ COMMITTED` + `SELECT ... FOR UPDATE` on the order row | Prevents racing with cancel/expiry |
| Refund | `FOR UPDATE` on the payment row | Prevents over-refunding |
| Reports | Read replica / `REPEATABLE READ` | |

**Rule:** never hold a DB transaction open across a Stripe/email call. Commit first, call out, then record the result in a new transaction.

---

## 11. Data Lifecycle and Retention

| Data | Retention | Mechanism |
|---|---|---|
| `refresh_tokens`, `password_reset_tokens` | Delete 7 days after expiry | Daily worker job |
| `idempotency_keys` | 24 h | Delete by `expires_at` |
| `outbox` (processed) | 14 days | Delete by `processed_at` |
| `webhook_events` | 90 days | Delete/archive by `received_at` |
| `stock_reservations` (resolved) | 30 days | Delete by `resolved_at` |
| `notifications_log` | 90 days | Archive |
| Orders, payments, refunds, history | **Keep** (financial/legal) | Partition by `created_at` (yearly) if large |
| `admin_audit_log` | 1 year+ | Archive |

---

## 12. Migrations and Seed Data

### 12.1 Migration order (Alembic)
Dependencies dictate creation order:

| # | Migration | Tables |
|---|---|---|
| 001 | Extensions, enums, `set_updated_at()` | n/a |
| 002 | Auth | `users`, `refresh_tokens`, `password_reset_tokens` |
| 003 | Catalog | `categories`, `products`, `product_variants`, `product_images` |
| 004 | Inventory (base) | `inventory` |
| 005 | Cart | `carts`, `cart_items` |
| 006 | Orders | `addresses`, `orders`, `order_items`, `order_status_history`, `shipments` |
| 007 | Reservations | `stock_reservations` (needs `orders`) |
| 008 | Payments | `payments`, `refunds`, `webhook_events` |
| 009 | Reviews | `reviews` |
| 010 | Platform | `outbox`, `idempotency_keys`, `notifications_log`, `admin_audit_log` |
| 011 | Search | `search_vector`, GIN/trigram indexes |
| 012 | Extra indexes and triggers | partial/reporting indexes, `updated_at` triggers |

> Policy: **expand → migrate → contract.** Add new columns as nullable/defaulted first, backfill, then tighten constraints in a later release. Large index builds use `CREATE INDEX CONCURRENTLY`.

### 12.2 Seed data (for demos)
- 1 admin + 3 customers
- ~8 top-level categories, ~25 subcategories
- 200 products with 1–4 variants each, images, realistic prices
- Inventory with a few **low-stock** and **one-left** items (for the concurrency demo)
- ~50 historical orders in different statuses (for dashboards)

---

## 13. Scaling the Database (talking points)

| Pressure | Step |
|---|---|
| Slow queries | `EXPLAIN (ANALYZE, BUFFERS)`, targeted indexes, `pg_stat_statements` |
| Connection count | PgBouncer (transaction pooling) |
| Read-heavy traffic | Redis cache, then read replicas for catalog/search/reports |
| Large `orders` / `order_items` | Range partitioning by `created_at` (monthly/yearly) |
| Search relevance/scale | Move to OpenSearch/Meilisearch, fed from the outbox |
| Hot SKU contention | Per-SKU Redis counter or queued checkout; keep DB as final arbiter |
| Multi-region | Out of scope for POC; Postgres logical replication or a managed global DB |

---

## 14. Design Decisions (summary)

| # | Decision | Reason |
|---|---|---|
| 1 | Money in integer cents | Avoids floating-point errors |
| 2 | Variants hold price and SKU | Uniform handling in cart, inventory, orders |
| 3 | Order snapshots (name, price, address) | History stays correct when the catalog changes |
| 4 | `inventory` split into `on_hand` + `reserved` | Reserve-then-commit supports unpaid carts without overselling |
| 5 | Reservations as rows with `expires_at` | Auditable, expirable by a simple worker query |
| 6 | `webhook_events` unique on provider event id | Idempotent payment processing |
| 7 | Outbox table | Reliable async side effects without a distributed transaction |
| 8 | Append-only `order_status_history` | Auditable timeline, simple debugging |
| 9 | Partial indexes for queue-like lookups | Small, fast, cheap to maintain |
| 10 | CHECK constraints for money/stock invariants | The database is the last line of defence against bugs |
