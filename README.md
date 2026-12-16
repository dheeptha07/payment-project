# Payment Lab

A portfolio learning project: a Spring Boot payment API with PostgreSQL transactions, Kafka delivery, a Python/scikit-learn fraud service and a React monitoring UI. This is a local demo using synthetic balances and risk data; it is **not suitable for real money or production use**.

## Run

Prerequisites: Docker Desktop with Compose, at least 4 GB of memory, and internet access for images and dependencies. From this directory:

```bash
docker compose up --build
```

Open http://localhost:3000. Kafka may take a minute to start; wait and retry if the first action fails. Create two users, sign into the second and click Refresh to get its account ID, then sign into the first and send a payment. Click Refresh to see processing. Every new user receives 100,000 demo cents; this is intentionally simulated money. The admin login is `admin@example.com` / `change-me-now` unless `ADMIN_EMAIL` and `ADMIN_PASSWORD` are set in the shell or `.env` before the first start. Admin creation only occurs if that email does not exist; changing the password environment variable does not reset an existing admin. To remove all local data, `docker compose down -v` destroys the database volume.

## How correctness works

1. The API writes a PENDING payment and outbox row in the same PostgreSQL transaction. `(sender_id, idempotency_key)` is unique: a retry with the same payload returns the existing payment; a different payload gives 409. The API acknowledges acceptance, not completion.
2. A scheduled publisher sends outbox entries to Kafka and marks them published after broker acknowledgment. A crash between these steps can publish duplicates. Multiple publishers may also publish the same row; the consumer must tolerate that.
3. The consumer calls the fraud service, then locks the payment row and exits if it is already final. It locks both account rows in UUID order and, in the same database transaction, checks funds, changes balances, inserts two signed ledger entries and marks the payment complete. A flagged or insufficient-funds payment moves no money. Simultaneous withdrawals cannot spend the same balance twice.
4. On consumer errors Spring Kafka retries three times, then publishes to `payment-requests.DLT`. A failed DLT publish is configured to fail rather than silently acknowledge. A DLT payment remains PENDING and requires operator investigation and manual replay (below). Kafka topics use single-broker development defaults. Database recovery depends on PostgreSQL volume survival. This setup does not provide replicated high availability.

Balances are integer cents in one implied currency. History is limited to the latest 100 entries; the admin view shows 200 and CSV exports up to 10,000. Fraud scoring is a tiny logistic regression model trained at startup on synthetic amount-only data plus a fixed amount rule. Scores have no demonstrated accuracy; flagged transfers are held, not automatically reviewed. There is no Redis in this first version: adding a cache to balance checks would complicate correctness, and no cache-performance claim is made.

## API

Use `Authorization: Bearer <token>` except on registration/login. Tokens expire after 24 hours, are stored as hashes, and are held only in browser memory. Money amounts are integer cents. Example:

```bash
curl -s localhost:8080/api/register -H 'Content-Type: application/json' -d '{"email":"alice@example.com","password":"password123"}'
curl -s localhost:8080/api/login -H 'Content-Type: application/json' -d '{"email":"alice@example.com","password":"password123"}'
curl -s localhost:8080/api/account -H "Authorization: Bearer $TOKEN"
curl -s localhost:8080/api/payments -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -H 'Idempotency-Key: payment-001' -d '{"recipientAccountId":"RECIPIENT_UUID","amountCents":2500}'
curl -s localhost:8080/api/payments -H "Authorization: Bearer $TOKEN"
```

Admin endpoints: `GET /api/admin/payments`, `GET /api/admin/analytics`, `GET /api/admin/report.csv`. User history includes incoming and outgoing payments. Admin reports are aggregate counts and total amounts per status.

## Failure recovery and inspection

A crash before the outbox mark can cause duplicate publication; a crash after settlement but before Kafka commits the offset can cause redelivery. Both are safe because final payments are checked under lock. If the fraud service remains down long enough to exhaust retries, the record goes to the DLT. After restoring it, an operator can republish a **known pending** ID by resetting its outbox row:

```bash
docker compose exec db psql -U payments -d payments -c "UPDATE outbox SET published_at=NULL WHERE payment_id='PAYMENT_UUID' AND EXISTS (SELECT 1 FROM payments WHERE id=outbox.payment_id AND status='PENDING');"
```

This does not remove the old DLT record. Keep an operational record and investigate the root cause first. A replay of a final payment is ignored. Inspect the DLT with Kafka tools inside the broker container; exact tool path can vary by image. This demo has no DLT dashboard or automatic redrive.

## Measure and verify

`scripts/load.py` submits concurrent requests with unique keys and reports acceptance throughput and p50/p95 latency. It does **not** measure settlement latency; inspect final statuses separately. For example:

```bash
TOKEN='login-token' RECIPIENT='recipient-uuid' N=100 WORKERS=10 python3 scripts/load.py
```

To demonstrate correctness, use two simultaneous requests with different keys whose combined amounts exceed the balance; after processing, only the affordable transfer should complete. Submit the same request/key twice and verify a single payment and two ledger entries. Restart the API and fraud service during a run; inspect payments, balances, and the DLT, then replay any pending payment as described above. Query ledger entries with `docker compose exec db psql -U payments -d payments` and compare sums per payment. These are experiment instructions, not a claim that the end-to-end scenarios have been executed in every environment.

## Limits and next steps

The demo lacks TLS, session revocation, rate limiting, password reset, secure secret management, migrations, detailed observability, configurable risk thresholds, a review workflow, currency handling, reconciliation and comprehensive automated integration tests. Kafka and Postgres are single instances. The seeded funds are not represented as double-entry funding transactions. Use isolated credentials and never expose the demo publicly. Before claiming reliability, add Testcontainers concurrency and crash/replay integration tests, instrument end-to-end latency and traces, use a real validated fraud dataset and document precision/recall, and test replicated deployment and disaster recovery. Redis, AWS deployment and a formal sync-vs-async performance comparison are future work.

An automated smoke test creates three disposable demo accounts and verifies concurrent overspending and idempotency using the running stack:

```bash
python3 scripts/smoke_test.py
```

The smoke test assumes the default starting balance and waits up to 60 seconds for each payment batch. It does not test crash recovery, inspect the DLT, or prove correctness under every timing scenario.
