# Payment Lab

A local payment-processing demo built to explore how a distributed system can accept transfers, protect balances, flag suspicious payments, and recover from processing failures.

**Status:** In progress  
**Scope:** Simulated money and synthetic fraud data  
**Deployment:** Local Docker Compose

> This project is for learning and demonstration. It is not production-ready and must not be used for real payments.

## Features

- User registration and login with expiring bearer sessions.
- Transfers between accounts using the recipient's registered email.
- Balances and transaction history displayed in Indian rupees.
- Duplicate-request protection using idempotency keys.
- Asynchronous payment processing through Kafka.
- Fraud detection using an amount rule and a synthetic-data machine learning model.
- Retries and a dead-letter topic for failed messages.
- An admin dashboard with transaction monitoring and CSV reports.

## Architecture

```mermaid
flowchart LR
    UI["React dashboard"] --> API["Spring Boot API"]
    API --> DB[("PostgreSQL")]
    DB --> OUT["Outbox publisher"]
    OUT --> K["Kafka"]
    K --> W["Payment worker"]
    W --> F["Fraud service"]
    W --> DB
    K --> DLT["Dead-letter topic"]
```

The API and worker are part of the same Spring Boot application. The fraud service runs separately. PostgreSQL, Kafka, the API, the fraud service, and the frontend run as separate containers locally.

### How a payment is processed

1. The API saves a `PENDING` payment and an outbox record together in a database transaction.
2. The outbox publisher sends the payment ID to Kafka.
3. A worker receives the message and requests a fraud score.
4. If the payment is flagged, it is held without transferring money.
5. Otherwise, the worker locks the payment and account rows, checks the balance, and updates the accounts and ledger in a database transaction.
6. If processing fails, the message is retried and may be sent to a dead-letter topic for investigation.

An accepted request is not necessarily a completed payment. The dashboard displays the current payment status.

### Preventing duplicate payments and overspending

Each payment request includes an **idempotency key**. Repeating the same request with the same key returns the existing payment. Reusing the key with different payment details returns a conflict.

The worker locks the relevant account rows in a consistent order before checking and changing balances. It also checks the payment's status under a lock so a repeated message does not settle an already completed payment again.

## Technology stack

| Component | Technology |
| --- | --- |
| API and payment worker | Java, Spring Boot, Spring Kafka |
| Database | PostgreSQL |
| Message broker | Apache Kafka |
| Fraud service | Python, FastAPI, scikit-learn |
| Frontend | React, Vite |
| Local deployment | Docker Compose |
| Verification | Python smoke test and load script |

## Run locally
### Get the project

Clone the repository and enter the project folder:

```bash
git clone https://github.com/dheeptha07/payment-project.git
cd payment-project
```

Start the application:

```bash
docker compose up --build
```

Once the services have started, open [http://localhost:3000](http://localhost:3000). The first build may take several minutes.

### Prerequisites

- Docker Desktop with Docker Compose
- Internet access for the initial downloads
- Python 3 to run the test scripts

### Start the application

From the project directory, run:

```bash
docker compose up --build
```

Open [http://localhost:3000](http://localhost:3000).

The first build may take several minutes. Kafka and the API may need additional time to become ready.

### Try a transfer

1. Create two user accounts.
2. Sign in as one user.
3. Enter the other user's registered email and a small amount.
4. Submit the payment.
5. Refresh the dashboard to check the payment status and balance.

Each new user starts with **₹1,000.00 in simulated funds**.

### Admin dashboard

For the local demo, sign in using:

```text
Email: admin@example.com
Password: change-me-now
```

The admin dashboard shows transaction statuses and allows a CSV report to be downloaded.

The admin email, password, and starting balance can be configured using the `ADMIN_EMAIL`, `ADMIN_PASSWORD`, and `DEMO_STARTING_BALANCE_CENTS` environment variables before the first startup.

Changing the admin password environment variable does not reset an existing admin account.

### Stop the application

```bash
docker compose down
```

This stops the containers while retaining the database volume.

To remove the database volume and its data as well:

```bash
docker compose down -v
```

## Currency and amounts

The interface displays amounts in Indian rupees and paise:

```text
100 paise = ₹1.00
```

The existing database and API still use field names such as `amount_cents` and `amountCents`. In this demo, each stored unit is interpreted as **one paisa**.

For example:

```json
{
  "recipientEmail": "recipient@example.com",
  "amountCents": 150
}
```

This represents a payment of **₹1.50**.

The CSV report's `amount_cents` column also contains amounts in paise. Currency exchange and multi-currency support are not implemented.

## API overview

Registration and login are public. Other endpoints require:

```text
Authorization: Bearer <token>
```

Admin endpoints also require the admin role. Sessions expire after 24 hours.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/api/register` | Create a user account |
| POST | `/api/login` | Obtain a bearer token |
| GET | `/api/account` | View the signed-in user's account and balance |
| POST | `/api/payments` | Submit a payment using an `Idempotency-Key` header |
| GET | `/api/payments` | View incoming and outgoing payments |
| GET | `/api/admin/payments` | View recent transactions as an administrator |
| GET | `/api/admin/analytics` | View counts and total amounts by status |
| GET | `/api/admin/report.csv` | Download a transaction report |

The payment API also supports `recipientAccountId` for the existing test scripts. Use either the recipient's email or account ID in a request.

Use a new idempotency key for a new payment. If retrying an uncertain request, reuse the same key with the same payment details.

## Fraud detection

The fraud service combines rule-based checks with a logistic regression model. It considers:

- **Payment amount**
- **Recent payment frequency:** the number of earlier attempts by the sender in the previous 10 minutes
- **Recipient history:** whether the sender has previously completed a payment to the recipient
- **Amount compared with recent history:** how the payment compares with the sender's completed payments over the previous 30 days, when at least three are available

The service applies two fixed rules:

1. Payments of **₹5,000 or more** are flagged by the amount rule.
2. A payment is flagged when the sender has made **10 or more prior payment attempts within the previous 10 minutes**.

Recent attempts include payments that are pending, declined, or flagged. The model can also flag a payment below either rule threshold.

The model is trained on a synthetic dataset with artificial labels. Its scores are not calibrated or validated against real fraud data, so this implementation is a demonstration rather than a real-world fraud detection system.

The worker calculates transaction context while processing a payment. Because the context is not saved as a snapshot when the request is accepted, it can change between retries or during concurrent activity.

## Testing

With the application running, execute:

```bash
python scripts/smoke_test.py
```

The smoke test creates demo accounts and checks that:

- Simultaneous withdrawals cannot overspend the starting balance in the tested scenario.
- Repeating the same payment request with the same idempotency key debits the account only once.
- Reusing an idempotency key with different payment details returns a conflict.

The test accounts remain in the local database. The script assumes the default starting balance.

### Fraud frequency test

With the application running:

```bash
python scripts/fraud_context_test.py
```

This test creates two demo accounts and submits 11 small payments. It checks that the first ten complete, the eleventh is flagged for high payment frequency, and the flagged payment does not change either balance.

The test accounts and payments remain in the local database.

### Failure scenarios tested locally

The following scenarios were exercised during development:

- A payment submitted while Kafka was stopped remained pending and completed after Kafka restarted.
- A payment failed while the fraud service was stopped, reached the dead-letter topic, and was manually replayed after the service recovered.
- In the replay test, the sender was debited once.
- A ₹5,000 payment was flagged by the amount rule, and the sender's balance did not change.

These observations come from individual local tests. They do not prove correctness under every possible failure or concurrency scenario.

## Performance measurement

The included `scripts/load.py` script submits concurrent payment requests and reports request acceptance throughput and latency.

One local run produced:

| Measurement | Result |
| --- | ---: |
| Requests | 100 |
| Concurrent workers | 10 |
| Successful HTTP responses | 100 |
| Request acceptance throughput | 26.63 requests/second |
| Median latency | 278.03 ms |
| 95th-percentile latency | 784.75 ms |

These results are from a single local run and are not production benchmarks.

The script measures **API request acceptance**, not the time taken for payments to complete settlement. Each request submits one paisa.

To run it, set the `TOKEN` environment variable to the sender's login token and `RECIPIENT` to the recipient's account UUID. Optional `N` and `WORKERS` environment variables control request count and concurrency.

> The 100-request result above was recorded before the frequency rule was added. With the current detector, a high-volume run can result in many payments being flagged even when the API accepts every request. Request acceptance throughput does not measure completed-payment throughput.
> 
## Failure recovery

If the fraud service is unavailable, the payment worker retries processing. After retries are exhausted, the message may be sent to:

```text
payment-requests.DLT
```

The payment remains pending until it is investigated and replayed.

After restoring the fraud service, an operator can reset the outbox record for a **known pending payment**:

```bash
docker compose exec db psql -U payments -d payments -c "UPDATE outbox SET published_at=NULL WHERE payment_id='PAYMENT_UUID' AND EXISTS (SELECT 1 FROM payments WHERE id=outbox.payment_id AND status='PENDING');"
```

Replace `PAYMENT_UUID` with the payment ID being recovered.

This causes the payment to be published again. It does not delete the historical dead-letter message. The project does not currently include automatic redrive or a dead-letter management dashboard.

## Current limitations

## Admin review of flagged payments

Administrators can review flagged payments from the transaction dashboard.

- **Approve:** Attempts to settle the payment after checking the sender's current balance.
- **Reject:** Marks the payment as rejected without moving money.
- **History:** Shows the decision, reviewer, note, outcome, and original fraud reason.

Funds are not reserved while a payment is flagged. An approved payment can therefore be declined if the sender no longer has sufficient funds.

Review decisions are restricted to administrators. A payment is locked during review so competing review requests cannot both settle it.

## Fraud analytics dashboard

The admin dashboard displays:

- Daily payment and flagged counts for the last seven calendar days.
- Flagged payment reasons, including reasons for payments already reviewed.

Dates are grouped by **payment creation date in UTC**. Historical flagged counts include reviewed payments, so a payment that was flagged and then approved can count as both flagged and completed.

The dashboard uses demo transactions and synthetic fraud scoring. A flagged payment is not a confirmed case of fraud.

### Analytics test

With the application running:

```bash
python scripts/fraud_insights_test.py
```

The test checks admin-only access and confirms that a reviewed payment remains in the historical flagged count with its original reason. It creates demo data that remains in the local database.

The analytics test also runs as part of the GitHub Actions integration workflow.

- The fraud model uses synthetic training data and artificial labels. Its scores have not been calibrated or validated against real fraud, and transaction context is not snapshotted at request acceptance.
- Kafka and PostgreSQL run as single instances locally.
- Replicated high availability and disaster recovery have not been demonstrated.
- Comprehensive integration and crash-recovery tests are still needed.
- End-to-end settlement latency and distributed tracing are not yet measured.
- TLS, production authentication controls, rate limiting, secret management, database migrations, and reconciliation need further work.
- Initial demo balances are not represented as funding ledger entries.
- Redis, AWS deployment, and a synchronous-versus-asynchronous performance comparison are future work.
