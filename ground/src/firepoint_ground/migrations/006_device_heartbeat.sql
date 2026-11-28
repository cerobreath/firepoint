ALTER TABLE devices
    ADD COLUMN last_heartbeat_at timestamptz,
    ADD COLUMN status jsonb;
