-- For fresh installs using the original schema, or manual MySQL administration.
-- Select the StudyWise database first and back it up. Do not run on another DB.
-- The Python migration is recommended; it checks the existing column type.
ALTER TABLE schedule_proposals MODIFY COLUMN summary MEDIUMTEXT NULL;
