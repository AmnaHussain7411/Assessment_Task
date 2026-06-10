# ViXa Platform — CIAM Onboarding (FastAPI MVP)

A working **FastAPI** backend implementing the MVP critical path from
*ViXa Platform — CIAM Onboarding Flow, Solution Architecture & MVP Plan*
(`ViXa_CIAM_Assessment.docx`).

The service is **identity-first** and **event-driven**: a customer registers,
verifies email/mobile, completes card verification, subscribes to a product, and
the licence is provisioned **asynchronously** so a slow payment never blocks the
user. Access to each product is gated by **entitlement claims** carried in a JWT.

Everything external (Stripe, SMS/email, reCAPTCHA, Ost Infinity, Kafka, Redis,
PostgreSQL) is **mocked behind clean boundaries** so the whole flow runs with
zero setup, while each boundary is the seam where a real provider drops in.

---

## Quick start

```bash
cd vixa_ciam
python -m pip install -r requirements.txt

# run the API
python -m uvicorn app.main:app --reload
# Swagger UI: http://127.0.0.1:8000/docs

# in a second terminal — narrated end-to-end walk of the critical path
python demo.py

# tests (full critical path + architectural guarantees)
python -m pytest -q
```

---

## How the code maps to the architecture document

The document describes **8 logical tiers** (doc §4–§5). Each is a package under
`app/`, so a component can later be extracted into its own microservice:

| Doc tier (§5)            | Package                | Key components |
|--------------------------|------------------------|----------------|
| 5.2 Edge & security      | `app/edge/`            | API gateway (JWT validation, **entitlement gate**, **rate limiting**), reCAPTCHA |
| 5.3 CIAM core            | `app/core/`            | **Onboarding orchestrator (saga)**, Auth service (JWT + rotating refresh), MFA/session |
| 5.4 Domain services      | `app/domain/`          | Organisation & site, Verification, Payments, Licensing & RBAC |
| 5.5 Event backbone       | `app/events/`          | Event bus + async workers + **dead-letter queue** |
| 5.6 System of record     | `app/sor/`             | **Anti-corruption layer** (idempotency) → Ost Infinity (mock) |
| 5.7 Platform             | `app/platform/`        | Data stores, **immutable audit log**, secrets vault |
| HTTP surface             | `app/api/`             | Routers per tier |

### Architectural principles demonstrated (doc §3)
- **Identity first** — products resolve from entitlement claims; logged-out = no entitlement.
- **Single source of truth** — Ost Infinity owns business data; CIAM owns only the digital identity (`app/sor` vs `app/platform/stores.py`).
- **Decoupled & event-driven** — payment confirmation is an event; a worker provisions the licence (`app/events/`).
- **Idempotent integration** — every write to Ost Infinity passes through the anti-corruption layer's idempotency keys (`app/sor/acl.py`).
- **Secure by default** — short-lived access JWT, rotating refresh in HTTP-only cookie, MFA step-up, rate limiting, audit trail.
- **Observable** — hash-chained immutable audit log (`GET /audit`), event/DLQ inspection (`GET /events`).

---

## Definition of Done (doc §15.6) — covered

| DoD item | Where |
|----------|-------|
| Register, verify email & mobile, card verification, subscribe | `/onboarding/register`, `/verification/*`, `/payments/*` |
| Login returns a token with entitlement claims; home shows only entitled products | `/auth/login`, `/products/home` |
| Payment confirmation provisions a licence **asynchronously**; product unlocks **without a code change** | `/payments/webhook` → event → `app/events/workers.py` |
| Admin can suspend/close an account; access is restricted | `/admin/account/state` (+ login block) |
| Flows covered by automated tests; security events audited; health visible | `tests/`, `/audit`, `/health` |

Verified live: see `demo.py` output — `entitlements` go from `[vixa_platform]`
to `[vixa_platform, vixa_xdr_xsiam]` after the payment webhook, with no restart.

---

## The 17 workflows (doc §10) — all implemented

| # | Workflow | Endpoint |
|---|----------|----------|
| 1 | Account register | `POST /onboarding/register` |
| 2 | Organisation creation | (saga, in register) |
| 3 | Site/s creation | (saga, in register) |
| 4 | reCAPTCHA verification | edge gate on register |
| 5 | Email verification | `POST /verification/email/send` + `/verify` |
| 6 | Mobile verification | `POST /verification/mobile/send` + `/verify` |
| 7 | Card verification (1-euro hold, 3DS) | `POST /payments/card/verify` |
| 8 | Login | `POST /auth/login` (+ `/auth/refresh`) |
| 9 | Update payment preferences | `POST /payments/method` |
| 10 | Domain verification (TXT/CNAME) | `POST /verification/domain/records` |
| 11 | Domain verified | `POST /verification/domain/verify` |
| 12 | Admin console | `GET /admin/console` |
| 13 | Products & services home | `GET /products/home` |
| 14 | Department / structure | `POST /organisation/departments` |
| 15 | Subscribe | `POST /payments/subscribe` |
| 16 | Assign licence (async) | `POST /payments/webhook` → worker |
| 17 | Suspend / close account | `POST /admin/account/state` |

Workflows 1–8 and 15–17 form the MVP critical path (doc §15.1); 9–14 were
scoped to later phases by the document but are implemented here too so the
deliverable covers the full §10 workflow table.

## Notable simplifications (and the real thing they stand in for)

- In-memory stores → PostgreSQL (identity) + Redis (sessions) — swap `app/platform/stores.py`.
- In-process async event bus → Kafka/RabbitMQ — swap `app/events/bus.py`.
- Mock payment gateway/webhook → Stripe (3-D Secure, real signatures) — `app/domain/payments.py`.
- OTP/MFA codes are returned as `dev_code`/`dev_mfa_code` **only for the demo**; in production they are sent over the channel and never returned.
