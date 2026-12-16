CREATE TABLE IF NOT EXISTS users (id UUID PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id UUID NOT NULL REFERENCES users(id), expires_at TIMESTAMPTZ NOT NULL);
CREATE TABLE IF NOT EXISTS accounts (id UUID PRIMARY KEY, user_id UUID UNIQUE NOT NULL REFERENCES users(id), balance_cents BIGINT NOT NULL CHECK (balance_cents >= 0));
CREATE TABLE IF NOT EXISTS payments (id UUID PRIMARY KEY, sender_id UUID NOT NULL REFERENCES accounts(id), recipient_id UUID NOT NULL REFERENCES accounts(id), amount_cents BIGINT NOT NULL CHECK (amount_cents > 0), idempotency_key TEXT NOT NULL, status TEXT NOT NULL, fraud_score DOUBLE PRECISION, reason TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(sender_id,idempotency_key), CHECK(sender_id <> recipient_id));
CREATE TABLE IF NOT EXISTS ledger_entries (id BIGSERIAL PRIMARY KEY, payment_id UUID NOT NULL REFERENCES payments(id), account_id UUID NOT NULL REFERENCES accounts(id), amount_cents BIGINT NOT NULL, UNIQUE(payment_id,account_id));
CREATE TABLE IF NOT EXISTS outbox (id BIGSERIAL PRIMARY KEY, payment_id UUID UNIQUE NOT NULL REFERENCES payments(id), published_at TIMESTAMPTZ);
CREATE INDEX IF NOT EXISTS payments_created_idx ON payments(created_at DESC);
CREATE INDEX IF NOT EXISTS payments_sender_created_idx ON payments(sender_id, created_at, id);
CREATE TABLE IF NOT EXISTS payment_reviews (
  id BIGSERIAL PRIMARY KEY,
  payment_id UUID NOT NULL UNIQUE REFERENCES payments(id),
  reviewer_id UUID NOT NULL REFERENCES users(id),
  decision TEXT NOT NULL CHECK (decision IN ('APPROVE', 'REJECT')),
  outcome TEXT NOT NULL CHECK (outcome IN ('COMPLETED', 'DECLINED', 'REJECTED')),
  note TEXT NOT NULL DEFAULT '',
  original_reason TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);