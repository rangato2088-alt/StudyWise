-- Select the existing StudyWise database first. Back up before execution.
-- MySQL DDL implicitly commits; do not run inside an application transaction.
CREATE TABLE IF NOT EXISTS `task_postponement_events` (
  `postponement_event_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `approved_block_id` BIGINT UNSIGNED NOT NULL,
  `event_at_utc` DATETIME(3) NOT NULL,
  UNIQUE KEY `uq_postponement_block` (`approved_block_id`),
  FOREIGN KEY (`approved_block_id`) REFERENCES `approved_schedule_blocks` (`approved_block_id`)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS `recommendation_postponement_evidence` (
  `recommendation_id` BIGINT UNSIGNED NOT NULL,
  `postponement_event_id` BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (`recommendation_id`, `postponement_event_id`),
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`),
  FOREIGN KEY (`postponement_event_id`) REFERENCES `task_postponement_events` (`postponement_event_id`)
) ENGINE=InnoDB;
