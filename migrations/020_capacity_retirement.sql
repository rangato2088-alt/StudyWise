-- StudyWise migration 020: capacity segment retirement.
-- Apply ONLY to a pre-migration database, after backup.
-- Do not run on a fresh schema that already has this column and index.
ALTER TABLE capacity_segments ADD COLUMN retired_at_utc DATETIME(3) NULL DEFAULT NULL;
CREATE INDEX ix_capacity_period_retirement ON capacity_segments (period_id, retired_at_utc, start_at_utc);
