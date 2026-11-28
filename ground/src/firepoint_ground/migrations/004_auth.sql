CREATE TABLE operators (
    oid            uuid PRIMARY KEY,
    tenant_id      uuid NOT NULL,
    name           text NOT NULL,
    email          text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    last_login_at  timestamptz NOT NULL DEFAULT now(),
    disabled_at    timestamptz
);

CREATE TABLE auth_sessions (
    id_hash       bytea PRIMARY KEY CHECK (octet_length(id_hash) = 32),
    oid           uuid NOT NULL REFERENCES operators(oid) ON DELETE CASCADE,
    roles         text[] NOT NULL CHECK (cardinality(roles) > 0),
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz NOT NULL DEFAULT now(),
    expires_at    timestamptz NOT NULL
);
CREATE INDEX auth_sessions_expires_ix ON auth_sessions (expires_at);
CREATE INDEX auth_sessions_last_seen_ix ON auth_sessions (last_seen_at);
CREATE INDEX auth_sessions_oid_ix ON auth_sessions (oid);

CREATE TABLE auth_pending (
    flow_hash      bytea PRIMARY KEY CHECK (octet_length(flow_hash) = 32),
    state_hash     bytea NOT NULL CHECK (octet_length(state_hash) = 32),
    nonce          text NOT NULL,
    code_verifier  text NOT NULL,
    return_to      text NOT NULL,
    expires_at     timestamptz NOT NULL
);
CREATE INDEX auth_pending_expires_ix ON auth_pending (expires_at);
