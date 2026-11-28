ALTER TABLE review_actions
    ADD COLUMN seq bigint,
    ADD COLUMN prev_hash bytea CHECK (octet_length(prev_hash) = 32),
    ADD COLUMN hash bytea CHECK (octet_length(hash) = 32);
CREATE UNIQUE INDEX review_actions_seq_ux ON review_actions (seq);
