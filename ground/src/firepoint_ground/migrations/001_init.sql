CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE devices (
    device_id     text PRIMARY KEY,
    label         text,
    token_hash    text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    revoked_at    timestamptz,
    last_seen_at  timestamptz,
    last_ip       inet
);

CREATE TABLE evidence (
    evidence_id             uuid PRIMARY KEY,
    schema_version          text NOT NULL,
    kind                    text NOT NULL,
    sensor                  text NOT NULL,
    observed_at             timestamptz NOT NULL,
    geom                    geometry(Geometry, 4326) NOT NULL,
    centroid                geometry(Point, 4326) NOT NULL,
    position_uncertainty_m  double precision NOT NULL CHECK (position_uncertainty_m >= 0),
    confidence              double precision NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    magnitude               double precision NOT NULL,
    magnitude_unit          text NOT NULL,
    area_m2                 double precision,
    scene_ids               text[] NOT NULL DEFAULT '{}',
    source                  text NOT NULL,
    device_id               text REFERENCES devices(device_id),
    crop_key                text,
    payload                 jsonb NOT NULL,
    ingested_at             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX evidence_geom_gix ON evidence USING gist (geom);
CREATE INDEX evidence_observed_ix ON evidence (observed_at DESC);
CREATE INDEX evidence_sensor_ix ON evidence (sensor, observed_at DESC);
CREATE INDEX evidence_device_ix ON evidence (device_id, observed_at DESC) WHERE device_id IS NOT NULL;

CREATE TABLE ingest_rejects (
    id           bigserial PRIMARY KEY,
    source       text NOT NULL,
    evidence_id  text,
    reason       text NOT NULL,
    item         jsonb NOT NULL,
    received_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE candidates (
    candidate_key           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    fusion_id               uuid NOT NULL,
    active                  boolean NOT NULL DEFAULT true,
    superseded_by           uuid REFERENCES candidates(candidate_key),
    rank                    integer NOT NULL,
    score                   double precision NOT NULL,
    confidence              double precision NOT NULL,
    sensors                 text[] NOT NULL,
    first_observed          timestamptz NOT NULL,
    last_observed           timestamptz NOT NULL,
    geom                    geometry(Geometry, 4326) NOT NULL,
    centroid                geometry(Point, 4326) NOT NULL,
    position_uncertainty_m  double precision NOT NULL,
    nearest_site            jsonb,
    rationale               text[] NOT NULL DEFAULT '{}',
    status                  text NOT NULL DEFAULT 'pending_review'
                            CHECK (status IN ('pending_review', 'confirmed', 'rejected')),
    status_changed_at       timestamptz NOT NULL DEFAULT now(),
    revision                bigint NOT NULL DEFAULT 1,
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX candidates_active_rank_ix ON candidates (rank) WHERE active;
CREATE INDEX candidates_geom_gix ON candidates USING gist (geom);

CREATE TABLE candidate_evidence (
    candidate_key  uuid NOT NULL REFERENCES candidates(candidate_key) ON DELETE CASCADE,
    evidence_id    uuid NOT NULL REFERENCES evidence(evidence_id),
    PRIMARY KEY (candidate_key, evidence_id)
);
CREATE INDEX candidate_evidence_ev_ix ON candidate_evidence (evidence_id);

CREATE TABLE review_actions (
    id             bigserial PRIMARY KEY,
    candidate_key  uuid NOT NULL REFERENCES candidates(candidate_key),
    from_status    text NOT NULL,
    to_status      text NOT NULL,
    actor          text NOT NULL,
    note           text,
    at             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX review_actions_cand_ix ON review_actions (candidate_key, at);

CREATE FUNCTION forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END $$;
CREATE TRIGGER review_actions_append_only BEFORE UPDATE OR DELETE ON review_actions
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE TABLE sites (
    site_id  text PRIMARY KEY,
    name     text NOT NULL,
    kind     text NOT NULL,
    weight   double precision NOT NULL CHECK (weight >= 0),
    source   text NOT NULL,
    geom     geometry(Point, 4326) NOT NULL
);
CREATE INDEX sites_geom_gix ON sites USING gist (geom);

CREATE TABLE screen_imports (
    run_name        text NOT NULL,
    digest          text NOT NULL,
    artefact_prefix text NOT NULL,
    evidence_total  integer NOT NULL,
    evidence_new    integer NOT NULL,
    imported_by     text NOT NULL,
    imported_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_name, digest)
);

CREATE TABLE event_outbox (
    id          bigserial PRIMARY KEY,
    subject     text NOT NULL,
    msg_id      text NOT NULL,
    payload     jsonb NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION notify_outbox() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify('event_outbox', '');
    RETURN NULL;
END $$;
CREATE TRIGGER event_outbox_notify AFTER INSERT ON event_outbox
    FOR EACH STATEMENT EXECUTE FUNCTION notify_outbox();
