-- 001: initial tables. Money is always whole rupees (BIGINT).

CREATE TABLE IF NOT EXISTS schema_migrations (
  version     TEXT PRIMARY KEY,
  applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE transactions (
  id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  date        DATE        NOT NULL,
  amount      BIGINT      NOT NULL CHECK (amount > 0),
  type        TEXT        NOT NULL CHECK (type IN ('income', 'expense')),
  category    TEXT        NOT NULL,
  kind        TEXT        CHECK (kind IN ('fixed', 'variable')),
  engine      TEXT        CHECK (engine IN ('salary', 'side', 'ownership')),
  note        TEXT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (type = 'income' OR engine IS NULL)
);
CREATE INDEX idx_transactions_date ON transactions (date);

CREATE TABLE budget_settings (
  id                INT    PRIMARY KEY CHECK (id = 1),
  monthly_income    BIGINT NOT NULL,
  savings_target    BIGINT NOT NULL,
  next_income_date  DATE   NOT NULL
);

CREATE TABLE fixed_bills (
  id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name     TEXT   NOT NULL,
  amount   BIGINT NOT NULL CHECK (amount > 0),
  due_day  INT    NOT NULL CHECK (due_day BETWEEN 1 AND 31),
  active   BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE balance_snapshots (
  id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  date    DATE   NOT NULL,
  amount  BIGINT NOT NULL
);

CREATE TABLE ranks (
  rank      INT    PRIMARY KEY,
  name      TEXT   NOT NULL,
  target    BIGINT NOT NULL,
  deadline  DATE   NOT NULL,
  kind      TEXT   NOT NULL CHECK (kind IN ('net_worth', 'fund', 'recurring_revenue', 'salary'))
);

CREATE TABLE assumptions (
  key    TEXT PRIMARY KEY,   -- income_growth, expense_growth, annual_return, inflation
  value  DOUBLE PRECISION NOT NULL
);

CREATE TABLE forecast_log (
  id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  made_on           DATE   NOT NULL,
  for_month         DATE   NOT NULL,   -- first day of the month
  predicted_saving  BIGINT NOT NULL,
  actual_saving     BIGINT
);
