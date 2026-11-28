-- Vocal Vault schema (Neon PostgreSQL)
-- Safe to run on every startup: everything is IF NOT EXISTS.

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS customers (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(100) NOT NULL,
    phone       VARCHAR(15),
    balance     NUMERIC(10,2) DEFAULT 0,
    updated_at  TIMESTAMP DEFAULT NOW()
);

-- One row per spoken command. Lets "Undo" roll back everything a single
-- multi-intent sentence created (credit + restock items together).
CREATE TABLE IF NOT EXISTS voice_commands (
    id              SERIAL PRIMARY KEY,
    raw_transcript  TEXT,
    intents         JSONB,
    undone          BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS transactions (
    id              SERIAL PRIMARY KEY,
    customer_id     INT REFERENCES customers(id) ON DELETE CASCADE,
    amount          NUMERIC(10,2) NOT NULL,
    type            VARCHAR(10) CHECK (type IN ('credit', 'payment')),
    raw_transcript  TEXT,
    created_at      TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS restock_items (
    id          SERIAL PRIMARY KEY,
    item_name   VARCHAR(100) NOT NULL,
    ordered     BOOLEAN DEFAULT FALSE,
    added_at    TIMESTAMP DEFAULT NOW()
);

-- Link rows to the voice command that created them (for multi-intent undo).
ALTER TABLE transactions  ADD COLUMN IF NOT EXISTS command_id INT REFERENCES voice_commands(id) ON DELETE SET NULL;
ALTER TABLE restock_items ADD COLUMN IF NOT EXISTS command_id INT REFERENCES voice_commands(id) ON DELETE SET NULL;

-- Fuzzy name search (pg_trgm)
CREATE INDEX IF NOT EXISTS idx_customers_name_trgm ON customers USING gin (lower(name) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_transactions_created ON transactions (created_at);
CREATE INDEX IF NOT EXISTS idx_transactions_command ON transactions (command_id);
CREATE INDEX IF NOT EXISTS idx_restock_command ON restock_items (command_id);
