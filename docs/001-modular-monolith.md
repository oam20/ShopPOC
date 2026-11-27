# ADR-001: Modular monolith over microservices

**Status:** Accepted
**Date:** 2026-11-27
**Deciders:** Om
**Related:** architecture.md (sections 1, 4, 5, 11), ecommerce-system-design.md (section 3)

## Context
The platform is a proof of concept built by one full-stack developer, intended to demonstrate end-to-end engineering. Checkout must be transactionally correct across orders, inventory, and payments. Operational capacity (deployments, monitoring, networking) is limited, and the system must be easy to run locally and cheap to host. The domain still has clear boundaries (catalog, cart, orders, inventory, payments, reviews) that may need independent scaling in future.

## Options considered
1. **Microservices:** one service and one database per domain.
2. **Modular monolith + separate worker process:** one codebase and one API deployable, strict internal module boundaries, shared PostgreSQL database with table ownership per module.
3. **Plain monolith:** single codebase with no enforced boundaries.

| Criterion | Microservices | Modular monolith | Plain monolith |
|---|---|---|---|
| Transactional correctness (stock + order + outbox) | Hard (sagas, eventual consistency) | Easy (one ACID transaction) | Easy |
| Build/ops effort for one developer | High | Low | Lowest |
| Local dev experience | Heavy | `docker compose up` | Simple |
| Ability to extract services later | Already separate | Good, if boundaries are respected | Poor |
| Independent scaling | Yes | Only after extraction | No |

## Decision
We will build a **modular monolith**: one FastAPI codebase organised into domain modules, deployed as a stateless API plus a **worker** process (same image, different command), with Next.js as a separate web app. Modules communicate through **in-process service interfaces** and **outbox events**, never through each other's tables.

## Consequences
**Positive**
- Single deployable, simple CI/CD, simple local setup.
- ACID transactions across modules where correctness matters (checkout).
- Clear seams (events, service interfaces) allow later extraction of Search, Payments, Inventory.

**Negative / trade-offs accepted**
- Boundaries are enforced by discipline and tooling, not by the network.
- Modules cannot scale independently until extracted.
- A bug or heavy load in one module can affect the whole API process.

**Risks and mitigations**
- *Boundary erosion (modules reaching into each other's tables):* enforce with import-linter rules and code review; document in architecture.md section 10.
- *Circular dependencies:* forbidden; use events for reverse notifications.

## Implementation rules
- [ ] Backend layout: `app/modules/<module>/{router,service,repo,models,schemas}.py` plus `app/core/`.
- [ ] A module's repository touches **only its own tables** (ownership table in database-design.md section 4).
- [ ] Cross-module calls go through the other module's **service** interface only.
- [ ] No circular imports between modules; `core` imports nothing from modules.
- [ ] Routers contain no business logic; services contain no HTTP concepts.
- [ ] Add an import-boundary check (e.g. `import-linter`) to CI.
- [ ] The worker reuses the same codebase and image as the API.
- [ ] Third-party SDKs (Stripe, email, storage) appear only inside adapter classes.

## Revisit when
- A module needs a materially different scaling profile (e.g. Search or Inventory under flash-sale load).
- More than one team owns the codebase and release coupling becomes painful.
- A module needs a different runtime (e.g. an ML recommendation service).
