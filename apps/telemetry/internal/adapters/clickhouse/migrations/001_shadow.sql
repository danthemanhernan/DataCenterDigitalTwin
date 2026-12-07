-- M1 migration 001: create an empty shadow with the current normalized schema.
-- The target identifier is validated before substitution. No production ALTER.
CREATE TABLE IF NOT EXISTS %s AS telemetry_raw
