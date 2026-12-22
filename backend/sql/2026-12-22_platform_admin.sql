-- Platform administration columns for existing PostgreSQL databases.
-- New tables (audit_logs, platform_settings, platform_notifications) are created by
-- Base.metadata.create_all at startup. This file adds the new columns to tables that already exist.
-- Idempotent: safe to run more than once.

ALTER TABLE organizations ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS suspension_reason VARCHAR(500);
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP;

ALTER TABLE users ADD COLUMN IF NOT EXISTS suspension_reason VARCHAR(500);
