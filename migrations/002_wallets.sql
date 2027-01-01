-- 002: wallets, transfers between them, money from parents and client project tags.

CREATE TABLE wallets (
  id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name             TEXT    NOT NULL UNIQUE,
  kind             TEXT    NOT NULL CHECK (kind IN ('cash', 'bank', 'card', 'other')),
  opening_balance  BIGINT  NOT NULL,             -- negative for a card you owe on
  opened_on        DATE    NOT NULL,             -- balance is before that day's spending
  is_default       BOOLEAN NOT NULL DEFAULT false,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- At most one default wallet.
CREATE UNIQUE INDEX idx_wallets_one_default ON wallets (is_default) WHERE is_default;

CREATE TABLE transfers (
  id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  date            DATE   NOT NULL,
  from_wallet_id  BIGINT NOT NULL REFERENCES wallets (id),
  to_wallet_id    BIGINT NOT NULL REFERENCES wallets (id),
  amount          BIGINT NOT NULL CHECK (amount > 0),
  note            TEXT,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (from_wallet_id <> to_wallet_id)
);
CREATE INDEX idx_transfers_date ON transfers (date);

-- wallet_id: which wallet the money came out of or went into.
-- from_parents: income your parents gave you, or an expense they paid for you directly.
-- project: the client project an income (or cost) belongs to, as free text.
ALTER TABLE transactions
  ADD COLUMN wallet_id    BIGINT REFERENCES wallets (id),
  ADD COLUMN from_parents BOOLEAN NOT NULL DEFAULT false,
  ADD COLUMN project      TEXT,
  ADD CONSTRAINT parents_income_has_no_engine
    CHECK (NOT (from_parents AND engine IS NOT NULL)),
  ADD CONSTRAINT parents_paid_expense_has_no_wallet
    CHECK (NOT (type = 'expense' AND from_parents AND wallet_id IS NOT NULL));
