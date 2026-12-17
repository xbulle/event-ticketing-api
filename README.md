# Event Ticketing API

![CI](https://github.com/xbulle/event-ticketing-api/actions/workflows/ci.yml/badge.svg)

A REST API for selling event tickets. Organizers publish events with seats; buyers hold a seat, pay through a payment gateway and receive a PDF ticket with a QR code by email.

The interesting parts are the problems every ticketing system has to solve:

- **No double booking.** Fifty people clicking the same seat at the same moment get exactly one booking and 49 clear "seat taken" responses. A test proves it.
- **Seat holds that expire.** A held seat is reserved for 10 minutes; if payment doesn't arrive, a background job releases it.
- **Payment webhooks that arrive twice.** The mock gateway (modelled on JazzCash/Easypaisa callbacks) sometimes sends the same callback twice. Each payment is still processed exactly once.
- **Tickets by email** generated in the background, so the API stays fast.
- **Caching and rate limiting** backed by Redis.

## Stack

Django 6.1 · Django REST Framework · PostgreSQL 17 · Celery + Redis · SimpleJWT · drf-spectacular (OpenAPI/Swagger) · ReportLab (PDF + QR) · pytest · Docker Compose · GitHub Actions

## Architecture

```mermaid
flowchart LR
    client([Client]) -->|REST + JWT| web[Django API]
    web --> db[(PostgreSQL)]
    web -->|cache, rate limits| redis[(Redis)]
    web -->|enqueue jobs| redis
    redis --> worker[Celery worker]
    beat[Celery beat] -->|every minute| redis
    worker --> db
    worker -->|ticket email| mail[Mailpit / SMTP]
    worker -->|signed callback| gateway[Mock payment gateway]
    gateway -->|POST webhook| web
```

| Service | Role |
|---|---|
| `web` | Django API on port 8000 |
| `db` | PostgreSQL: all data, row locks and constraints |
| `redis` | Celery message broker (db 0) and Django cache/rate-limit store (db 1) |
| `worker` | Runs background jobs: expire holds, send gateway callbacks, email tickets |
| `beat` | Scheduler: sweeps expired holds every 60 seconds |
| `mailpit` | Catches outgoing email in development; inbox at http://localhost:8025 |

## How a purchase works

```mermaid
sequenceDiagram
    participant B as Buyer
    participant API as Django API
    participant W as Celery worker
    participant G as Mock gateway
    B->>API: POST /api/bookings/ {seat_id}
    API->>API: lock seat row, create HELD booking (expires in 10 min)
    API-->>W: schedule expire_hold at expires_at
    B->>API: POST /api/payments/ {booking_id}
    API-->>B: payment reference + checkout_url
    B->>G: POST checkout_url {outcome: success}
    G-->>W: deliver signed callback (sometimes twice)
    W->>API: POST /api/webhooks/payment-gateway/
    API->>API: verify signature, record event, confirm booking, issue ticket
    API-->>W: send_ticket_email after commit
    W->>B: email with PDF ticket
```

## Design decisions

### Preventing double booking

Two layers, in `bookings/services.py` and `bookings/models.py`:

1. **Row lock.** `hold_seat` runs in a transaction and does `SELECT ... FOR UPDATE` on the seat row (`select_for_update(of=("self",))`). Concurrent requests for the same seat queue up behind the lock; each one sees the previous booking and gets `409 Conflict`. Only the seat row is locked (not the joined event row), so bookings for *different* seats of the same event don't block each other.
2. **Partial unique constraint.** The database enforces "at most one booking per seat whose status is `held` or `confirmed`" (`UniqueConstraint(fields=["seat"], condition=Q(status__in=[...]))`). Even if application code had a bug, Postgres would refuse the second row.

`tests/test_concurrency.py` starts 50 threads behind a barrier and fires them at one seat: exactly one `201`, forty-nine `409`. With the row lock removed, several requests slip past the availability check at once and only the constraint stops them, which is why both layers exist.

### Expiring holds

- When a hold is created, `expire_hold` is scheduled with Celery's `eta` for the moment it expires. It's scheduled with `transaction.on_commit`, so a task is never queued for a booking that was rolled back.
- `expire_hold` is a single conditional `UPDATE ... WHERE status = 'held' AND expires_at <= now()`. If a payment confirms the booking at the same moment, the update simply matches zero rows; it can never expire a confirmed booking.
- Celery beat runs `release_expired_holds` every minute as a safety net in case a scheduled task is lost.
- `hold_seat` also reclaims stale holds itself, so a seat is bookable the instant its hold runs out, even before the job runs.

### Idempotent payment webhooks

`payments/services.py::process_gateway_event`:

- **Authenticity:** each callback carries `X-Gateway-Signature`, an HMAC-SHA256 of the raw body with a shared secret, compared in constant time. Forged callbacks get `403`.
- **Exactly-once:** every callback has an `event_id`; the first thing processing does is insert it into `WebhookEvent`, which has a unique constraint. A repeat delivery finds it already there and returns `"duplicate"` without touching anything.
- **State machine:** the payment row is locked and only a `pending` payment can change. A different event for an already-settled payment returns `"already_processed"`.
- **Late payments:** if the hold already expired when the money arrives, the payment is marked `refund_required` instead of confirming a seat someone else may now hold.
- The webhook always answers `200` for duplicates so the gateway stops retrying.

### Tickets

On confirmation a `Ticket` with a random UUID code is created. After the transaction commits, `send_ticket_email` renders a PDF (ReportLab, QR code containing the ticket code) and emails it. The task retries with backoff on SMTP errors and records `emailed_at`, so a retry never sends a second email. Buyers can also download the PDF from `GET /api/bookings/{id}/ticket/`.

### Caching and rate limits

- The public event list is cached in Redis. Instead of hunting down every cached page when an event changes, cache keys include a version number; a signal bumps the version after the change commits, which makes all old entries unreachable at once.
- `POST /api/bookings/` and `POST /api/auth/login/` use DRF's `ScopedRateThrottle` (10/minute by default). Counters live in Redis, so the limit holds across multiple API processes.

### Roles

`buyer`, `organizer` and `admin`, stored on the custom `User` model. Anyone can sign up as a buyer or organizer; `admin` can only be granted by staff. Organizers manage only their own events (object-level permission); admins can moderate any event; only buyers can book.

## Running it

Requirements: Docker Desktop.

```bash
cp .env.example .env        # then set SECRET_KEY, POSTGRES_PASSWORD, PAYMENT_WEBHOOK_SECRET
docker compose up --build
docker compose exec web python manage.py createsuperuser
```

| URL | What |
|---|---|
| http://localhost:8000/api/docs/ | Swagger UI (use **Authorize** with `Bearer <access token>`) |
| http://localhost:8000/admin/ | Django admin |
| http://localhost:8025 | Mailpit inbox (ticket emails) |

### Try the whole flow

1. `POST /api/auth/register/` an organizer and a buyer, then `POST /api/auth/login/` to get tokens.
2. As the organizer: `POST /api/events/`, `POST /api/events/{id}/seats/` (a list of seats), then `PATCH /api/events/{id}/` with `{"is_published": true}`.
3. As the buyer: `POST /api/bookings/` with `{"seat_id": ...}`, then `POST /api/payments/` with `{"booking_id": ...}`.
4. `POST` to the returned `checkout_url` with `{"outcome": "success"}`. Within a second the booking is `confirmed` and the ticket is in Mailpit.

### Running without Docker for the API

Start only the infrastructure, then run Django and Celery locally (on Windows Celery needs `--pool=solo`):

```bash
docker compose up -d db redis mailpit
python -m pip install -r requirements-dev.txt
python manage.py migrate
python manage.py runserver
python -m celery -A config worker --pool=solo -l info
python -m celery -A config beat -l info
```

## Tests

```bash
docker compose up -d db
python -m pytest
```

52 tests covering auth and roles, event permissions, seat holds and expiry, the 50-way concurrency race, webhook signatures and duplicates, late payments, tickets and email, caching and rate limits. CI runs them on every push against a real PostgreSQL service, along with a missing-migrations check and OpenAPI schema validation.

## API overview

| Method | Path | Who |
|---|---|---|
| POST | `/api/auth/register/` | anyone |
| POST | `/api/auth/login/`, `/api/auth/refresh/` | anyone |
| GET | `/api/auth/me/` | logged in |
| GET | `/api/events/`, `/api/events/{id}/` | anyone (drafts only for their organizer) |
| POST/PATCH/DELETE | `/api/events/`, `/api/events/{id}/` | organizer (own events), admin |
| GET | `/api/events/mine/` | organizer |
| GET/POST | `/api/events/{id}/seats/` | anyone / event owner |
| GET/POST | `/api/bookings/` | buyer |
| POST | `/api/bookings/{id}/cancel/` | booking owner |
| GET | `/api/bookings/{id}/ticket/` | booking owner (PDF) |
| GET/POST | `/api/payments/` | booking owner |
| POST | `/api/webhooks/payment-gateway/` | payment gateway (signed) |
| POST | `/api/mock-gateway/checkout/{reference}/` | simulates the buyer paying on the gateway |

## Project layout

```
config/      settings, URLs, Celery app
accounts/    custom User with roles, registration, JWT login, role permissions
events/      events and seats, organizer permissions, list caching
bookings/    holds with row locking, expiry tasks, tickets (PDF + email)
payments/    payments, signed idempotent webhooks, mock gateway
tests/       pytest suite
```
