-- ============================================================
-- Telegram Transaction Ingest
-- Linking (one-time codes), chat<->user map, pending confirmation state.
-- Apply via Supabase MCP (apply_migration) or the SQL editor.
-- ============================================================

-- ---- ONE-TIME LINK CODES ----
CREATE TABLE IF NOT EXISTS telegram_link_codes (
  code TEXT PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE telegram_link_codes ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users manage own telegram link codes"
  ON telegram_link_codes FOR ALL
  USING (auth.uid() = user_id)
  WITH CHECK (auth.uid() = user_id);

-- ---- CHAT <-> USER LINK ----
CREATE TABLE IF NOT EXISTS telegram_links (
  user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  chat_id BIGINT NOT NULL UNIQUE,
  default_account_id UUID REFERENCES accounts(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE telegram_links ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users manage own telegram link"
  ON telegram_links FOR ALL
  USING (auth.uid() = user_id)
  WITH CHECK (auth.uid() = user_id);

-- ---- PENDING CONFIRMATION STATE ----
-- id is an app-generated short token (fits Telegram's 64-byte callback_data).
CREATE TABLE IF NOT EXISTS telegram_pending (
  id TEXT PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  chat_id BIGINT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('awaiting_confirm', 'awaiting_category')),
  payload JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE telegram_pending ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users manage own telegram pending"
  ON telegram_pending FOR ALL
  USING (auth.uid() = user_id)
  WITH CHECK (auth.uid() = user_id);

CREATE INDEX IF NOT EXISTS idx_telegram_pending_chat ON telegram_pending(chat_id);
