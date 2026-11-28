ALTER TABLE candidates
    ADD COLUMN passability text CHECK (passability IN ('passable', 'passable_with_difficulties', 'not_passable')),
    ADD COLUMN passability_changed_at timestamptz;
ALTER TABLE review_actions
    ADD COLUMN event_type text NOT NULL DEFAULT 'review' CHECK (event_type IN ('review', 'passability'));
CREATE INDEX review_actions_event_type_ix ON review_actions (event_type, seq);
