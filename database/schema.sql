-- STUDYWISE FINAL v3.0 | THIRD NORMAL FORM (3NF) DATABASE SCHEMA
-- MySQL 8.0.16+ / InnoDB / utf8mb4 / UTC DATETIME(3)
-- INDEPENDENT database: DO NOT run this on top of studywise_full.
-- This is the recommended relational source of truth; volatile custom AVL,
-- Max Heap, interval AVL and Directed Graph indexes are built in app memory.
-- All five paid advice types and verified payment/subscription flow are included.
-- Business constraints spanning rows (cycle detection, one standalone unit,
-- ownership, no overlapping slots, no fake reserve, recommendation eligibility,
-- no mutation of approved snapshots) are enforced by application services/tests.
-- Six-factor proposed priority formula: 8U+5I+3W+2B+D+A (max 100).
-- U/I/W/B/D are 1-5 except B 0-5; A is 0-5. Difficulty is a
-- time-of-evaluation snapshot of the executable task's input rating.
-- Daily focus caps and manual focus-window input have been removed.
-- Focus-time recommendations are inferred from verified history only,
-- subject to paid entitlement + current consent + readiness gates.
-- Subject and academic task type are separate choices: 7 common types + Other.
-- Other is lookup ID 8: its free-text label is required by CHECK.
-- A subtask can override main type; standalone inherits the main type.
-- A consent event stores Boolean Yes/No; current consent = latest event,
-- and no event means NO consent. No duplicate current-state flag is stored.
-- Fresh-install CREATE script, not an ALTER migration. It creates a separate
-- database so the existing uploaded schema/database stays unchanged.
-- No pricing, provider credentials, or live subscriptions are predefined.

CREATE DATABASE IF NOT EXISTS `studywise_3nf_final`
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE `studywise_3nf_final`;

-- =========================================================
-- A. ACCOUNTS, AUTHENTICATION, SETTINGS, CONSENT
-- =========================================================
CREATE TABLE `users` (
  `user_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `public_id` CHAR(36) NOT NULL UNIQUE,
  `display_name` VARCHAR(160) NOT NULL,
  `email` VARCHAR(254) NOT NULL UNIQUE,
  `email_verified_at_utc` DATETIME(3) NULL,
  `account_status` ENUM('ACTIVE','SUSPENDED','CLOSED') NOT NULL DEFAULT 'ACTIVE',
  `session_version` INT UNSIGNED NOT NULL DEFAULT 1,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `updated_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  CHECK (`display_name` <> '')
) ENGINE=InnoDB;

CREATE TABLE `auth_identities` (
  `identity_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `provider_code` ENUM('PASSWORD','GOOGLE','MICROSOFT','OTHER') NOT NULL,
  `provider_subject` VARCHAR(255) NULL,
  `password_hash` VARCHAR(255) NULL,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  UNIQUE KEY `uq_user_provider` (`user_id`,`provider_code`),
  UNIQUE KEY `uq_external_identity` (`provider_code`,`provider_subject`),
  CHECK ((`provider_code`='PASSWORD' AND `password_hash` IS NOT NULL AND `provider_subject` IS NULL)
     OR (`provider_code`<>'PASSWORD' AND `provider_subject` IS NOT NULL AND `password_hash` IS NULL)),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE `auth_action_tokens` (
  `token_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `token_hash` CHAR(64) NOT NULL UNIQUE,
  `purpose` ENUM('VERIFY_EMAIL','RESET_PASSWORD') NOT NULL,
  `expires_at_utc` DATETIME(3) NOT NULL,
  `consumed_at_utc` DATETIME(3) NULL,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `failed_attempts` TINYINT UNSIGNED NOT NULL DEFAULT 0,
  CONSTRAINT `chk_token_attempts` CHECK (`failed_attempts` <= 5),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE `user_preferences` (
  `user_id` BIGINT UNSIGNED PRIMARY KEY,
  `timezone_name` VARCHAR(64) NOT NULL,
  `study_style` ENUM('25_5','35_10','50_10','UNSURE') NOT NULL DEFAULT 'UNSURE',
  `temporary_25_5_trial` BOOLEAN NOT NULL DEFAULT FALSE,
  `updated_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Each student decision creates a NEW event; do not overwrite old rows.
-- TRUE = allowed history analysis; FALSE = refused/revoked consent.
-- This app has exactly one consent purpose: personalised history analysis.
-- The backend reads the latest event; an absent event means FALSE.
CREATE TABLE `personalization_consents` (
  `consent_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `consent_granted` BOOLEAN NOT NULL,
  `explanation_version` VARCHAR(30) NOT NULL,
  `decided_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  CHECK (`consent_granted` IN (0,1)),
  INDEX `ix_consent_user_history` (`user_id`,`decided_at_utc`,`consent_id`),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
) ENGINE=InnoDB;

-- =========================================================
-- B. PERIODS AND REAL STUDY AVAILABILITY
-- =========================================================
CREATE TABLE `planning_periods` (
  `period_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `start_date` DATE NOT NULL,
  `end_date` DATE NOT NULL,
  `length_kind` ENUM('7_DAYS','14_DAYS','CALENDAR_MONTH','CUSTOM') NOT NULL,
  `allocation_percent` TINYINT UNSIGNED NOT NULL,
  `period_status` ENUM('DRAFT','ACTIVE','CLOSED') NOT NULL DEFAULT 'DRAFT',
  `input_revision` BIGINT UNSIGNED NOT NULL DEFAULT 1,
  `active_user_key` BIGINT UNSIGNED GENERATED ALWAYS AS
    (IF(`period_status`='ACTIVE',`user_id`,NULL)) STORED,
  UNIQUE KEY `uq_one_active_period_per_user` (`active_user_key`),
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  CHECK (`start_date`<=`end_date`),
  CHECK (`allocation_percent` IN (70,80,90,100)),
  INDEX `ix_period_user_status` (`user_id`,`period_status`,`start_date`),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
) ENGINE=InnoDB;

CREATE TABLE `availability_rules` (
  `availability_rule_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `period_id` BIGINT UNSIGNED NOT NULL,
  `rule_kind` ENUM('ONE_DATE','WEEKLY') NOT NULL,
  `specific_local_date` DATE NULL,
  `iso_weekday` TINYINT UNSIGNED NULL,
  `start_local_time` TIME NOT NULL,
  `end_local_time` TIME NOT NULL,
  `valid_from_date` DATE NULL,
  `valid_to_date` DATE NULL,
  `is_enabled` BOOLEAN NOT NULL DEFAULT TRUE,
  CHECK (`iso_weekday` IS NULL OR `iso_weekday` BETWEEN 1 AND 7),
  CHECK ((`rule_kind`='ONE_DATE' AND `specific_local_date` IS NOT NULL AND `iso_weekday` IS NULL)
      OR (`rule_kind`='WEEKLY' AND `specific_local_date` IS NULL AND `iso_weekday` IS NOT NULL)),
  CHECK (`valid_to_date` IS NULL OR `valid_from_date` IS NULL OR `valid_to_date`>=`valid_from_date`),
  FOREIGN KEY (`period_id`) REFERENCES `planning_periods` (`period_id`) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE `availability_occurrences` (
  `occurrence_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `availability_rule_id` BIGINT UNSIGNED NOT NULL,
  `local_date` DATE NOT NULL,
  `start_at_utc` DATETIME(3) NOT NULL,
  `end_at_utc` DATETIME(3) NOT NULL,
  CHECK (`end_at_utc`>`start_at_utc`),
  UNIQUE KEY `uq_rule_occurrence` (`availability_rule_id`,`start_at_utc`,`end_at_utc`),
  INDEX `ix_occurrence_window` (`start_at_utc`,`end_at_utc`),
  FOREIGN KEY (`availability_rule_id`) REFERENCES `availability_rules` (`availability_rule_id`) ON DELETE CASCADE
) ENGINE=InnoDB;

-- =========================================================
-- C. ACADEMIC TASKS, SUBJECTS, TASK TYPES, DIRECTED GRAPH
-- =========================================================
-- Seven everyday academic categories + Other (the eighth option).
-- User-defined text for Other is stored with the task, not as a new type.
CREATE TABLE `academic_task_types` (
  `task_type_id` TINYINT UNSIGNED PRIMARY KEY,
  `task_type_code` VARCHAR(40) NOT NULL UNIQUE,
  `task_type_name` VARCHAR(120) NOT NULL UNIQUE,
  `sort_order` TINYINT UNSIGNED NOT NULL UNIQUE,
  `is_enabled` BOOLEAN NOT NULL DEFAULT TRUE,
  CHECK (`task_type_id` BETWEEN 1 AND 8),
  CHECK (`sort_order` BETWEEN 1 AND 8)
) ENGINE=InnoDB;

INSERT INTO `academic_task_types` (`task_type_id`,`task_type_code`,`task_type_name`,`sort_order`) VALUES
  (1,'ASSIGNMENT','Assignment / Coursework',1),
  (2,'STUDY','Study / Learning',2),
  (3,'REVISION','Revision / Practice',3),
  (4,'EXAM_PREP','Exam / Quiz Preparation',4),
  (5,'PROJECT','Project / Practical',5),
  (6,'RESEARCH','Research / Report Writing',6),
  (7,'PRESENTATION','Presentation / Group Work',7),
  (8,'OTHER','Other',8);

CREATE TABLE `subjects` (
  `subject_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `subject_name` VARCHAR(120) NOT NULL,
  UNIQUE KEY `uq_subject_user_name` (`user_id`,`subject_name`),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
) ENGINE=InnoDB;

CREATE TABLE `main_tasks` (
  `main_task_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `subject_id` BIGINT UNSIGNED NULL,
  `task_type_id` TINYINT UNSIGNED NOT NULL,
  `other_task_type_name` VARCHAR(120) NULL,
  `title` VARCHAR(240) NOT NULL,
  `notes` TEXT NULL,
  `task_kind` ENUM('STANDALONE','GROUP') NOT NULL,
  `deadline_at_utc` DATETIME(3) NULL,
  `importance` TINYINT UNSIGNED NOT NULL,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `updated_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  `deleted_at_utc` DATETIME(3) NULL,
  CHECK (`importance` BETWEEN 1 AND 5),
  CHECK ((`task_type_id`=8 AND `other_task_type_name` IS NOT NULL AND TRIM(`other_task_type_name`)<>'')
     OR (`task_type_id`<>8 AND `other_task_type_name` IS NULL)),
  INDEX `ix_main_task_due_window` (`user_id`,`deadline_at_utc`,`main_task_id`),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`),
  FOREIGN KEY (`subject_id`) REFERENCES `subjects` (`subject_id`),
  FOREIGN KEY (`task_type_id`) REFERENCES `academic_task_types` (`task_type_id`)
) ENGINE=InnoDB;

CREATE TABLE `executable_tasks` (
  `task_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `main_task_id` BIGINT UNSIGNED NOT NULL,
  `unit_kind` ENUM('STANDALONE','SUBTASK') NOT NULL,
  `subtask_title` VARCHAR(240) NULL,
  `task_type_id` TINYINT UNSIGNED NULL,
  `other_task_type_name` VARCHAR(120) NULL,
  `remaining_focus_minutes` INT UNSIGNED NOT NULL,
  `difficulty` TINYINT UNSIGNED NOT NULL,
  `splitting_allowed` BOOLEAN NOT NULL DEFAULT TRUE,
  `progress_state` ENUM('NOT_STARTED','IN_PROGRESS','COMPLETED') NOT NULL DEFAULT 'NOT_STARTED',
  `completed_at_utc` DATETIME(3) NULL,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `updated_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  CHECK (`difficulty` BETWEEN 1 AND 5),
  CHECK ((`unit_kind`='STANDALONE' AND `subtask_title` IS NULL
             AND `task_type_id` IS NULL AND `other_task_type_name` IS NULL)
      OR (`unit_kind`='SUBTASK' AND `subtask_title` IS NOT NULL)),
  CHECK ((`task_type_id` IS NULL AND `other_task_type_name` IS NULL)
      OR (`task_type_id`=8 AND `other_task_type_name` IS NOT NULL AND TRIM(`other_task_type_name`)<>'')
      OR (`task_type_id` IS NOT NULL AND `task_type_id`<>8 AND `other_task_type_name` IS NULL)),
  CHECK ((`progress_state`='COMPLETED' AND `remaining_focus_minutes`=0)
      OR (`progress_state`<>'COMPLETED' AND `remaining_focus_minutes`>0)),
  INDEX `ix_task_units_main` (`main_task_id`,`progress_state`),
  FOREIGN KEY (`main_task_id`) REFERENCES `main_tasks` (`main_task_id`),
  FOREIGN KEY (`task_type_id`) REFERENCES `academic_task_types` (`task_type_id`)
) ENGINE=InnoDB;

CREATE TABLE `task_dependencies` (
  `predecessor_task_id` BIGINT UNSIGNED NOT NULL,
  `successor_task_id` BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (`predecessor_task_id`,`successor_task_id`),
  CHECK (`predecessor_task_id`<>`successor_task_id`),
  FOREIGN KEY (`predecessor_task_id`) REFERENCES `executable_tasks` (`task_id`),
  FOREIGN KEY (`successor_task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

-- A persisted snapshot of an evaluation, NOT the custom heap itself.
CREATE TABLE `priority_evaluations` (
  `priority_evaluation_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `task_id` BIGINT UNSIGNED NOT NULL,
  `evaluated_at_utc` DATETIME(3) NOT NULL,
  `urgency_u` TINYINT UNSIGNED NOT NULL,
  `importance_i` TINYINT UNSIGNED NOT NULL,
  `workload_w` TINYINT UNSIGNED NOT NULL,
  `dependency_b` TINYINT UNSIGNED NOT NULL,
  `difficulty_d` TINYINT UNSIGNED NOT NULL,
  `waiting_age_a` TINYINT UNSIGNED NOT NULL,
  `priority_score` SMALLINT UNSIGNED GENERATED ALWAYS AS
    (8*`urgency_u`+5*`importance_i`+3*`workload_w`+2*`dependency_b`+`difficulty_d`+`waiting_age_a`) STORED,
  `capacity_before_deadline_minutes` INT UNSIGNED NOT NULL,
  `overdue_flag` BOOLEAN NOT NULL DEFAULT FALSE,
  CHECK (`urgency_u` BETWEEN 1 AND 5 AND `importance_i` BETWEEN 1 AND 5
     AND `workload_w` BETWEEN 1 AND 5 AND `dependency_b` BETWEEN 0 AND 5
     AND `difficulty_d` BETWEEN 1 AND 5 AND `waiting_age_a` BETWEEN 0 AND 5),
  INDEX `ix_priority_evaluation_by_task` (`task_id`,`evaluated_at_utc`),
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

-- =========================================================
-- D. PROPOSALS, CONFLICT EXPLANATIONS, IMMUTABLE APPROVALS
-- =========================================================
CREATE TABLE `what_if_scenarios` (
  `scenario_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `period_id` BIGINT UNSIGNED NOT NULL,
  `title` VARCHAR(240) NOT NULL,
  `scenario_status` ENUM('DRAFT','PREVIEWED','APPLIED','DISCARDED') NOT NULL DEFAULT 'DRAFT',
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `updated_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  FOREIGN KEY (`period_id`) REFERENCES `planning_periods` (`period_id`)
) ENGINE=InnoDB;

CREATE TABLE `schedule_proposals` (
  `proposal_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `period_id` BIGINT UNSIGNED NOT NULL,
  `scenario_id` BIGINT UNSIGNED NULL,
  `source_input_revision` BIGINT UNSIGNED NOT NULL,
  `proposal_reason` ENUM('INITIAL','RECOVERY','RESTORE','WHAT_IF','PAID_SUGGESTION','USER_EDIT') NOT NULL,
  `proposal_status` ENUM('DRAFT','READY','APPROVED','REJECTED','STALE') NOT NULL DEFAULT 'DRAFT',
  `summary` TEXT NULL,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `decided_at_utc` DATETIME(3) NULL,
  FOREIGN KEY (`period_id`) REFERENCES `planning_periods` (`period_id`),
  FOREIGN KEY (`scenario_id`) REFERENCES `what_if_scenarios` (`scenario_id`)
) ENGINE=InnoDB;

CREATE TABLE `proposal_blocks` (
  `proposal_block_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `proposal_id` BIGINT UNSIGNED NOT NULL,
  `task_id` BIGINT UNSIGNED NULL,
  `block_kind` ENUM('STUDY','BREAK','RESERVE') NOT NULL,
  `original_capacity_kind` ENUM('NORMAL','RESERVE') NOT NULL,
  `start_at_utc` DATETIME(3) NOT NULL,
  `end_at_utc` DATETIME(3) NOT NULL,
  CHECK (`end_at_utc`>`start_at_utc`),
  CHECK ((`block_kind`='STUDY' AND `task_id` IS NOT NULL)
     OR (`block_kind`<>'STUDY' AND `task_id` IS NULL)),
  CHECK (`block_kind`<>'RESERVE' OR `original_capacity_kind`='RESERVE'),
  INDEX `ix_proposed_block_window` (`proposal_id`,`start_at_utc`),
  FOREIGN KEY (`proposal_id`) REFERENCES `schedule_proposals` (`proposal_id`) ON DELETE CASCADE,
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

CREATE TABLE `proposal_unplaced_tasks` (
  `proposal_id` BIGINT UNSIGNED NOT NULL,
  `task_id` BIGINT UNSIGNED NOT NULL,
  `unplaced_minutes` INT UNSIGNED NOT NULL,
  `reason_code` ENUM('CAPACITY','CONTINUOUS_SLOT','DEPENDENCY','LOCK','SEARCH_UNRESOLVED','OTHER') NOT NULL,
  `explanation` VARCHAR(800) NOT NULL,
  PRIMARY KEY (`proposal_id`,`task_id`),
  CHECK (`unplaced_minutes`>0),
  FOREIGN KEY (`proposal_id`) REFERENCES `schedule_proposals` (`proposal_id`) ON DELETE CASCADE,
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

CREATE TABLE `approved_schedule_versions` (
  `version_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `period_id` BIGINT UNSIGNED NOT NULL,
  `approved_proposal_id` BIGINT UNSIGNED NOT NULL UNIQUE,
  `version_number` INT UNSIGNED NOT NULL,
  `approved_at_utc` DATETIME(3) NOT NULL,
  `superseded_at_utc` DATETIME(3) NULL,
  `change_summary` VARCHAR(700) NULL,
  `active_period_key` BIGINT UNSIGNED GENERATED ALWAYS AS
      (IF(`superseded_at_utc` IS NULL,`period_id`,NULL)) STORED,
  UNIQUE KEY `uq_period_version_no` (`period_id`,`version_number`),
  UNIQUE KEY `uq_active_version_per_period` (`active_period_key`),
  FOREIGN KEY (`period_id`) REFERENCES `planning_periods` (`period_id`),
  FOREIGN KEY (`approved_proposal_id`) REFERENCES `schedule_proposals` (`proposal_id`)
) ENGINE=InnoDB;

CREATE TABLE `approved_schedule_blocks` (
  `approved_block_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `version_id` BIGINT UNSIGNED NOT NULL,
  `source_proposal_block_id` BIGINT UNSIGNED NULL,
  `task_id` BIGINT UNSIGNED NULL,
  `block_kind` ENUM('STUDY','BREAK','RESERVE') NOT NULL,
  `original_capacity_kind` ENUM('NORMAL','RESERVE') NOT NULL,
  `start_at_utc` DATETIME(3) NOT NULL,
  `end_at_utc` DATETIME(3) NOT NULL,
  CHECK (`end_at_utc`>`start_at_utc`),
  CHECK ((`block_kind`='STUDY' AND `task_id` IS NOT NULL)
     OR (`block_kind`<>'STUDY' AND `task_id` IS NULL)),
  CHECK (`block_kind`<>'RESERVE' OR `original_capacity_kind`='RESERVE'),
  INDEX `ix_approved_block_window` (`version_id`,`start_at_utc`),
  FOREIGN KEY (`version_id`) REFERENCES `approved_schedule_versions` (`version_id`),
  FOREIGN KEY (`source_proposal_block_id`) REFERENCES `proposal_blocks` (`proposal_block_id`),
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

CREATE TABLE `schedule_block_lock_events` (
  `lock_event_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `approved_block_id` BIGINT UNSIGNED NOT NULL,
  `event_kind` ENUM('LOCK','UNLOCK') NOT NULL,
  `event_at_utc` DATETIME(3) NOT NULL,
  `note` VARCHAR(500) NULL,
  INDEX `ix_locks_block_time` (`approved_block_id`,`event_at_utc`),
  FOREIGN KEY (`approved_block_id`) REFERENCES `approved_schedule_blocks` (`approved_block_id`)
) ENGINE=InnoDB;

CREATE TABLE `proposal_change_items` (
  `change_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `proposal_id` BIGINT UNSIGNED NOT NULL,
  `old_block_id` BIGINT UNSIGNED NULL,
  `new_proposal_block_id` BIGINT UNSIGNED NULL,
  `change_kind` ENUM('ADD','MOVE','REMOVE','KEEP') NOT NULL,
  `reason` VARCHAR(600) NOT NULL,
  FOREIGN KEY (`proposal_id`) REFERENCES `schedule_proposals` (`proposal_id`) ON DELETE CASCADE,
  FOREIGN KEY (`old_block_id`) REFERENCES `approved_schedule_blocks` (`approved_block_id`),
  FOREIGN KEY (`new_proposal_block_id`) REFERENCES `proposal_blocks` (`proposal_block_id`)
) ENGINE=InnoDB;

-- =========================================================
-- E. RESERVE PROVENANCE, REAL-TIME CAPACITY, RISK EVIDENCE
-- =========================================================
CREATE TABLE `capacity_segments` (
  `capacity_segment_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `period_id` BIGINT UNSIGNED NOT NULL,
  `source_availability_occurrence_id` BIGINT UNSIGNED NULL,
  `start_at_utc` DATETIME(3) NOT NULL,
  `end_at_utc` DATETIME(3) NOT NULL,
  `initial_capacity_kind` ENUM('NORMAL','RESERVE') NOT NULL,
  `retired_at_utc` DATETIME(3) NULL DEFAULT NULL,
  CHECK (`end_at_utc`>`start_at_utc`),
  INDEX `ix_capacity_period_time` (`period_id`,`start_at_utc`),
  INDEX `ix_capacity_period_retirement` (`period_id`,`retired_at_utc`,`start_at_utc`),
  FOREIGN KEY (`period_id`) REFERENCES `planning_periods` (`period_id`),
  FOREIGN KEY (`source_availability_occurrence_id`) REFERENCES `availability_occurrences` (`occurrence_id`)
) ENGINE=InnoDB;

CREATE TABLE `capacity_ledger_events` (
  `ledger_event_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `capacity_segment_id` BIGINT UNSIGNED NOT NULL,
  `approved_block_id` BIGINT UNSIGNED NULL,
  `event_key` CHAR(36) NOT NULL UNIQUE,
  `event_kind` ENUM('RESERVED','CONSUMED','RELEASED','EXPIRED','CORRECTED') NOT NULL,
  `affected_minutes` INT UNSIGNED NOT NULL,
  `occurred_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `reason` VARCHAR(700) NULL,
  CHECK (`affected_minutes`>0),
  FOREIGN KEY (`capacity_segment_id`) REFERENCES `capacity_segments` (`capacity_segment_id`),
  FOREIGN KEY (`approved_block_id`) REFERENCES `approved_schedule_blocks` (`approved_block_id`)
) ENGINE=InnoDB;

CREATE TABLE `deadline_risk_evaluations` (
  `risk_evaluation_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `period_id` BIGINT UNSIGNED NOT NULL,
  `task_id` BIGINT UNSIGNED NOT NULL,
  `evaluated_at_utc` DATETIME(3) NOT NULL,
  `remaining_minutes` INT UNSIGNED NOT NULL,
  `usable_minutes_before_deadline` INT UNSIGNED NOT NULL,
  `risk_state` ENUM('ON_TRACK','AT_RISK','OVERDUE','UNRESOLVED_SEARCH') NOT NULL,
  `reason_code` ENUM('NONE','INSUFFICIENT_TIME','CONTINUOUS_SLOT','DEPENDENCY','LOCK','HEURISTIC_SEARCH') NOT NULL,
  `explanation` VARCHAR(800) NOT NULL,
  INDEX `ix_risk_task_time` (`task_id`,`evaluated_at_utc`),
  FOREIGN KEY (`period_id`) REFERENCES `planning_periods` (`period_id`),
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

-- =========================================================
-- F. TIMER EVENTS, HUMAN-CONFIRMED WORK, CORRECTIONS
-- =========================================================
CREATE TABLE `work_sessions` (
  `session_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `task_id` BIGINT UNSIGNED NOT NULL,
  `approved_block_id` BIGINT UNSIGNED NULL,
  `session_state` ENUM('STARTED','PAUSED','STOPPED','REVIEW_REQUIRED','FINALIZED','MISSED') NOT NULL,
  `opened_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `closed_at_utc` DATETIME(3) NULL,
  INDEX `ix_work_session_task` (`task_id`,`opened_at_utc`),
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`),
  FOREIGN KEY (`approved_block_id`) REFERENCES `approved_schedule_blocks` (`approved_block_id`)
) ENGINE=InnoDB;

CREATE TABLE `timer_events` (
  `timer_event_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `session_id` BIGINT UNSIGNED NOT NULL,
  `client_event_uuid` CHAR(36) NOT NULL,
  `device_token` VARCHAR(160) NULL,
  `event_kind` ENUM('START','PAUSE','RESUME','STOP','START_BREAK','END_BREAK') NOT NULL,
  `event_at_utc` DATETIME(3) NOT NULL,
  `synced_at_utc` DATETIME(3) NULL,
  `event_state` ENUM('VERIFIED','NEEDS_REVIEW','REJECTED') NOT NULL DEFAULT 'NEEDS_REVIEW',
  UNIQUE KEY `uq_timer_session_client_event` (`session_id`,`client_event_uuid`),
  INDEX `ix_timer_event_order` (`session_id`,`event_at_utc`),
  FOREIGN KEY (`session_id`) REFERENCES `work_sessions` (`session_id`)
) ENGINE=InnoDB;

-- One current record per session. Editing REPLACES values; revisions below
-- preserve audit history. Time recorded is not automatic task completion.
CREATE TABLE `work_logs` (
  `work_log_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `session_id` BIGINT UNSIGNED NOT NULL UNIQUE,
  `actual_study_minutes` INT UNSIGNED NOT NULL,
  `actual_break_minutes` INT UNSIGNED NOT NULL DEFAULT 0,
  `outcome` ENUM('COMPLETED','PARTIAL','NOT_COMPLETED','MISSED','UNKNOWN') NOT NULL,
  `remaining_work_minutes_after` INT UNSIGNED NULL,
  `verification_state` ENUM('VERIFIED','UNCERTAIN','CONFLICTED') NOT NULL DEFAULT 'UNCERTAIN',
  `student_note` TEXT NULL,
  `recorded_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `updated_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  CHECK (`outcome`<>'COMPLETED' OR `remaining_work_minutes_after`=0),
  FOREIGN KEY (`session_id`) REFERENCES `work_sessions` (`session_id`)
) ENGINE=InnoDB;

CREATE TABLE `work_log_revisions` (
  `work_log_revision_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `work_log_id` BIGINT UNSIGNED NOT NULL,
  `revision_number` INT UNSIGNED NOT NULL,
  `actual_study_minutes` INT UNSIGNED NOT NULL,
  `actual_break_minutes` INT UNSIGNED NOT NULL,
  `outcome` ENUM('COMPLETED','PARTIAL','NOT_COMPLETED','MISSED','UNKNOWN') NOT NULL,
  `remaining_work_minutes_after` INT UNSIGNED NULL,
  `verification_state` ENUM('VERIFIED','UNCERTAIN','CONFLICTED') NOT NULL,
  `student_note` TEXT NULL,
  `change_note` VARCHAR(700) NULL,
  `changed_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  UNIQUE KEY `uq_work_log_revision_no` (`work_log_id`,`revision_number`),
  FOREIGN KEY (`work_log_id`) REFERENCES `work_logs` (`work_log_id`)
) ENGINE=InnoDB;

CREATE TABLE `period_reviews` (
  `review_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `period_id` BIGINT UNSIGNED NOT NULL UNIQUE,
  `created_at_utc` DATETIME(3) NOT NULL,
  `review_note` TEXT NULL,
  FOREIGN KEY (`period_id`) REFERENCES `planning_periods` (`period_id`)
) ENGINE=InnoDB;

-- Carry-forward REFERENCES the same executable task: never clone the task.
CREATE TABLE `period_carry_forward_items` (
  `from_period_id` BIGINT UNSIGNED NOT NULL,
  `to_period_id` BIGINT UNSIGNED NOT NULL,
  `task_id` BIGINT UNSIGNED NOT NULL,
  `remaining_minutes_at_transfer` INT UNSIGNED NOT NULL,
  `approved_at_utc` DATETIME(3) NOT NULL,
  PRIMARY KEY (`from_period_id`,`to_period_id`,`task_id`),
  CHECK (`from_period_id`<>`to_period_id`),
  FOREIGN KEY (`from_period_id`) REFERENCES `planning_periods` (`period_id`),
  FOREIGN KEY (`to_period_id`) REFERENCES `planning_periods` (`period_id`),
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

-- =========================================================
-- G. NORMALIZED WHAT-IF INPUTS (ISOLATED / NEVER AUTO-APPLIED)
-- =========================================================
CREATE TABLE `scenario_period_adjustments` (
  `scenario_id` BIGINT UNSIGNED PRIMARY KEY,
  `proposed_allocation_percent` TINYINT UNSIGNED NULL,
  CHECK (`proposed_allocation_percent` IS NULL OR `proposed_allocation_percent` IN (70,80,90,100)),
  FOREIGN KEY (`scenario_id`) REFERENCES `what_if_scenarios` (`scenario_id`) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE `scenario_availability_adjustments` (
  `adjustment_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `scenario_id` BIGINT UNSIGNED NOT NULL,
  `adjustment_kind` ENUM('ADD','REMOVE') NOT NULL,
  `start_at_utc` DATETIME(3) NOT NULL,
  `end_at_utc` DATETIME(3) NOT NULL,
  CHECK (`end_at_utc`>`start_at_utc`),
  FOREIGN KEY (`scenario_id`) REFERENCES `what_if_scenarios` (`scenario_id`) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE `scenario_task_adjustments` (
  `scenario_id` BIGINT UNSIGNED NOT NULL,
  `task_id` BIGINT UNSIGNED NOT NULL,
  `proposed_remaining_focus_minutes` INT UNSIGNED NOT NULL,
  PRIMARY KEY (`scenario_id`,`task_id`),
  FOREIGN KEY (`scenario_id`) REFERENCES `what_if_scenarios` (`scenario_id`) ON DELETE CASCADE,
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

CREATE TABLE `scenario_hypothetical_tasks` (
  `hypothetical_task_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `scenario_id` BIGINT UNSIGNED NOT NULL,
  `title` VARCHAR(240) NOT NULL,
  `subject_id` BIGINT UNSIGNED NULL,
  `task_type_id` TINYINT UNSIGNED NOT NULL,
  `other_task_type_name` VARCHAR(120) NULL,
  `deadline_at_utc` DATETIME(3) NULL,
  `importance` TINYINT UNSIGNED NOT NULL,
  `difficulty` TINYINT UNSIGNED NOT NULL,
  `estimated_focus_minutes` INT UNSIGNED NOT NULL,
  `splitting_allowed` BOOLEAN NOT NULL DEFAULT TRUE,
  CHECK (`importance` BETWEEN 1 AND 5),
  CHECK (`difficulty` BETWEEN 1 AND 5),
  CHECK (`estimated_focus_minutes`>0),
  CHECK ((`task_type_id`=8 AND `other_task_type_name` IS NOT NULL AND TRIM(`other_task_type_name`)<>'')
     OR (`task_type_id`<>8 AND `other_task_type_name` IS NULL)),
  FOREIGN KEY (`scenario_id`) REFERENCES `what_if_scenarios` (`scenario_id`) ON DELETE CASCADE,
  FOREIGN KEY (`subject_id`) REFERENCES `subjects` (`subject_id`),
  FOREIGN KEY (`task_type_id`) REFERENCES `academic_task_types` (`task_type_id`)
) ENGINE=InnoDB;

CREATE TABLE `scenario_missed_blocks` (
  `scenario_id` BIGINT UNSIGNED NOT NULL,
  `approved_block_id` BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (`scenario_id`,`approved_block_id`),
  FOREIGN KEY (`scenario_id`) REFERENCES `what_if_scenarios` (`scenario_id`) ON DELETE CASCADE,
  FOREIGN KEY (`approved_block_id`) REFERENCES `approved_schedule_blocks` (`approved_block_id`)
) ENGINE=InnoDB;

-- =========================================================
-- H. PAID PERSONALIZATION: READINESS + FIVE TYPES OF ADVICE
-- =========================================================
CREATE TABLE `recommendation_readiness_evaluations` (
  `readiness_evaluation_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `evaluated_at_utc` DATETIME(3) NOT NULL,
  `history_start_date` DATE NOT NULL,
  `history_end_date` DATE NOT NULL,
  `elapsed_eligible_days` SMALLINT UNSIGNED NOT NULL,
  `distinct_active_dates` SMALLINT UNSIGNED NOT NULL,
  `verified_work_session_count` INT UNSIGNED NOT NULL,
  `global_ready` BOOLEAN NOT NULL,
  `explanation` VARCHAR(900) NULL,
  CHECK (`history_end_date`>=`history_start_date`),
  INDEX `ix_readiness_user_time` (`user_id`,`evaluated_at_utc`),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
) ENGINE=InnoDB;

-- Exactly five types in the V1 specification. Type-specific gates are distinct.
CREATE TABLE `recommendation_type_readiness` (
  `readiness_evaluation_id` BIGINT UNSIGNED NOT NULL,
  `recommendation_type` ENUM('WORK_TIME','DURATION','PERCENTAGE','EARLIER_START','SMALLER_STEPS') NOT NULL,
  `relevant_example_count` INT UNSIGNED NOT NULL,
  `type_ready` BOOLEAN NOT NULL,
  `reason` VARCHAR(900) NULL,
  PRIMARY KEY (`readiness_evaluation_id`,`recommendation_type`),
  FOREIGN KEY (`readiness_evaluation_id`)
    REFERENCES `recommendation_readiness_evaluations` (`readiness_evaluation_id`) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE `recommendations` (
  `recommendation_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `readiness_evaluation_id` BIGINT UNSIGNED NOT NULL,
  `recommendation_type` ENUM('WORK_TIME','DURATION','PERCENTAGE','EARLIER_START','SMALLER_STEPS') NOT NULL,
  `generated_at_utc` DATETIME(3) NOT NULL,
  `evidence_start_date` DATE NOT NULL,
  `evidence_end_date` DATE NOT NULL,
  `evidence_record_count` INT UNSIGNED NOT NULL,
  `reason` TEXT NOT NULL,
  `limitation` TEXT NULL,
  `recommendation_state` ENUM('PENDING','PREVIEWED','APPLIED','DISMISSED') NOT NULL DEFAULT 'PENDING',
  `applied_schedule_proposal_id` BIGINT UNSIGNED NULL,
  CHECK (`evidence_end_date`>=`evidence_start_date`),
  INDEX `ix_recommendation_type` (`recommendation_type`,`generated_at_utc`),
  FOREIGN KEY (`readiness_evaluation_id`,`recommendation_type`)
    REFERENCES `recommendation_type_readiness` (`readiness_evaluation_id`,`recommendation_type`),
  FOREIGN KEY (`applied_schedule_proposal_id`) REFERENCES `schedule_proposals` (`proposal_id`)
) ENGINE=InnoDB;

-- 1. Better work times: one or more candidate windows inside availability.
CREATE TABLE `recommendation_work_time_windows` (
  `recommendation_id` BIGINT UNSIGNED NOT NULL,
  `candidate_number` SMALLINT UNSIGNED NOT NULL,
  `iso_weekday` TINYINT UNSIGNED NOT NULL,
  `start_local_time` TIME NOT NULL,
  `end_local_time` TIME NOT NULL,
  `supporting_session_count` INT UNSIGNED NOT NULL,
  PRIMARY KEY (`recommendation_id`,`candidate_number`),
  CHECK (`iso_weekday` BETWEEN 1 AND 7),
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`)
) ENGINE=InnoDB;

-- 2. More realistic duration: editable duration for a comparable task.
CREATE TABLE `recommendation_duration_changes` (
  `recommendation_id` BIGINT UNSIGNED PRIMARY KEY,
  `task_id` BIGINT UNSIGNED NOT NULL,
  `suggested_remaining_focus_minutes` INT UNSIGNED NOT NULL,
  `estimation_method` ENUM('MEDIAN_DURATION','MEDIAN_ESTIMATE_RATIO') NOT NULL,
  CHECK (`suggested_remaining_focus_minutes`>0),
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`),
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

-- 3. Scheduling percentage: choose among 70/80/90/100, compare each.
CREATE TABLE `recommendation_percentage_changes` (
  `recommendation_id` BIGINT UNSIGNED PRIMARY KEY,
  `recommended_allocation_percent` TINYINT UNSIGNED NOT NULL,
  CHECK (`recommended_allocation_percent` IN (70,80,90,100)),
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`)
) ENGINE=InnoDB;

CREATE TABLE `recommendation_percentage_options` (
  `recommendation_id` BIGINT UNSIGNED NOT NULL,
  `tested_allocation_percent` TINYINT UNSIGNED NOT NULL,
  `projected_unplaced_minutes` INT UNSIGNED NOT NULL,
  `calculated_normal_minutes` INT UNSIGNED NOT NULL,
  `calculated_reserve_minutes` INT UNSIGNED NOT NULL,
  PRIMARY KEY (`recommendation_id`,`tested_allocation_percent`),
  CHECK (`tested_allocation_percent` IN (70,80,90,100)),
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`)
) ENGINE=InnoDB;

-- 4. Earlier starting date: never edit the task's actual deadline.
CREATE TABLE `recommendation_earlier_start_changes` (
  `recommendation_id` BIGINT UNSIGNED PRIMARY KEY,
  `task_id` BIGINT UNSIGNED NOT NULL,
  `proposed_start_at_utc` DATETIME(3) NOT NULL,
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`),
  FOREIGN KEY (`task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

-- 5. Smaller steps: one recommendation may contain several editable steps.
CREATE TABLE `recommendation_smaller_step_changes` (
  `recommendation_id` BIGINT UNSIGNED PRIMARY KEY,
  `target_task_id` BIGINT UNSIGNED NOT NULL,
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`),
  FOREIGN KEY (`target_task_id`) REFERENCES `executable_tasks` (`task_id`)
) ENGINE=InnoDB;

CREATE TABLE `recommendation_smaller_step_items` (
  `recommendation_id` BIGINT UNSIGNED NOT NULL,
  `step_order` SMALLINT UNSIGNED NOT NULL,
  `suggested_step_title` VARCHAR(240) NOT NULL,
  `suggested_focus_minutes` INT UNSIGNED NULL,
  PRIMARY KEY (`recommendation_id`,`step_order`),
  CHECK (`suggested_focus_minutes` IS NULL OR `suggested_focus_minutes`>0),
  FOREIGN KEY (`recommendation_id`)
    REFERENCES `recommendation_smaller_step_changes` (`recommendation_id`)
) ENGINE=InnoDB;

-- Trace the exact verified work used as evidence without JSON arrays.
CREATE TABLE `recommendation_work_log_evidence` (
  `recommendation_id` BIGINT UNSIGNED NOT NULL,
  `work_log_id` BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (`recommendation_id`,`work_log_id`),
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`),
  FOREIGN KEY (`work_log_id`) REFERENCES `work_logs` (`work_log_id`)
) ENGINE=InnoDB;

CREATE TABLE `recommendation_period_evidence` (
  `recommendation_id` BIGINT UNSIGNED NOT NULL,
  `review_id` BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (`recommendation_id`,`review_id`),
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`),
  FOREIGN KEY (`review_id`) REFERENCES `period_reviews` (`review_id`)
) ENGINE=InnoDB;

-- =========================================================
-- I. FULL PAYMENT, SUBSCRIPTION, REFUND & ENTITLEMENT LIFECYCLE
-- =========================================================
-- Pricing/provider/refund choices are OPEN; tables support later configuration.
CREATE TABLE `billing_products` (
  `billing_product_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `product_code` VARCHAR(80) NOT NULL UNIQUE,
  `title` VARCHAR(180) NOT NULL,
  `description` TEXT NULL,
  `is_enabled` BOOLEAN NOT NULL DEFAULT FALSE,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
) ENGINE=InnoDB;

-- Separate price versions: a subscription keeps the price originally selected.
CREATE TABLE `billing_prices` (
  `billing_price_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `billing_product_id` BIGINT UNSIGNED NOT NULL,
  `amount_minor_units` BIGINT UNSIGNED NOT NULL,
  `currency_code` CHAR(3) NOT NULL,
  `billing_interval` ENUM('ONE_TIME','MONTHLY','YEARLY') NOT NULL,
  `valid_from_utc` DATETIME(3) NOT NULL,
  `valid_until_utc` DATETIME(3) NULL,
  `is_available` BOOLEAN NOT NULL DEFAULT FALSE,
  CHECK (`amount_minor_units`>0),
  CHECK (`valid_until_utc` IS NULL OR `valid_until_utc`>`valid_from_utc`),
  INDEX `ix_prices_product_time` (`billing_product_id`,`is_available`),
  FOREIGN KEY (`billing_product_id`) REFERENCES `billing_products` (`billing_product_id`)
) ENGINE=InnoDB;

CREATE TABLE `checkout_sessions` (
  `checkout_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `billing_price_id` BIGINT UNSIGNED NOT NULL,
  `provider_name` VARCHAR(70) NOT NULL,
  `provider_checkout_ref` VARCHAR(255) NULL,
  `checkout_status` ENUM('PENDING','COMPLETED','FAILED','CANCELED','EXPIRED') NOT NULL DEFAULT 'PENDING',
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `expires_at_utc` DATETIME(3) NULL,
  UNIQUE KEY `uq_checkout_provider_ref` (`provider_name`,`provider_checkout_ref`),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`),
  FOREIGN KEY (`billing_price_id`) REFERENCES `billing_prices` (`billing_price_id`)
) ENGINE=InnoDB;

-- Idempotency: provider name + external event ID MUST be unique.
-- Verify provider signature and trust only backend-confirmed events.
CREATE TABLE `payment_provider_events` (
  `provider_event_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `provider_name` VARCHAR(70) NOT NULL,
  `external_event_ref` VARCHAR(255) NOT NULL,
  `event_type` VARCHAR(120) NOT NULL,
  `signature_verified` BOOLEAN NOT NULL DEFAULT FALSE,
  `payload_sha256` CHAR(64) NULL,
  `received_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `processed_at_utc` DATETIME(3) NULL,
  `processing_state` ENUM('RECEIVED','VERIFIED','APPLIED','IGNORED','REJECTED') NOT NULL DEFAULT 'RECEIVED',
  UNIQUE KEY `uq_provider_event_ref` (`provider_name`,`external_event_ref`)
) ENGINE=InnoDB;

CREATE TABLE `subscriptions` (
  `subscription_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `user_id` BIGINT UNSIGNED NOT NULL,
  `billing_price_id` BIGINT UNSIGNED NOT NULL,
  `provider_name` VARCHAR(70) NOT NULL,
  `provider_subscription_ref` VARCHAR(255) NULL,
  `subscription_status` ENUM('PENDING','ACTIVE','PAST_DUE','CANCELED','EXPIRED') NOT NULL DEFAULT 'PENDING',
  `cancel_at_period_end` BOOLEAN NOT NULL DEFAULT FALSE,
  `canceled_at_utc` DATETIME(3) NULL,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  UNIQUE KEY `uq_subscription_provider_ref` (`provider_name`,`provider_subscription_ref`),
  INDEX `ix_subscription_owner` (`user_id`,`subscription_status`),
  FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`),
  FOREIGN KEY (`billing_price_id`) REFERENCES `billing_prices` (`billing_price_id`)
) ENGINE=InnoDB;

-- Payment belongs to either an initial checkout OR a subscription renewal.
CREATE TABLE `payment_transactions` (
  `payment_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `checkout_id` BIGINT UNSIGNED NULL,
  `subscription_id` BIGINT UNSIGNED NULL,
  `provider_name` VARCHAR(70) NOT NULL,
  `provider_payment_ref` VARCHAR(255) NULL,
  `amount_minor_units` BIGINT UNSIGNED NOT NULL,
  `currency_code` CHAR(3) NOT NULL,
  `payment_status` ENUM('PENDING','SUCCEEDED','FAILED','PARTIALLY_REFUNDED','REFUNDED') NOT NULL,
  `paid_at_utc` DATETIME(3) NULL,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  CHECK ((`checkout_id` IS NOT NULL AND `subscription_id` IS NULL)
      OR (`checkout_id` IS NULL AND `subscription_id` IS NOT NULL)),
  UNIQUE KEY `uq_payment_provider_ref` (`provider_name`,`provider_payment_ref`),
  FOREIGN KEY (`checkout_id`) REFERENCES `checkout_sessions` (`checkout_id`),
  FOREIGN KEY (`subscription_id`) REFERENCES `subscriptions` (`subscription_id`)
) ENGINE=InnoDB;

-- One row per real billing cycle. Retry/payment failure must not invent access.
CREATE TABLE `subscription_billing_periods` (
  `subscription_period_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `subscription_id` BIGINT UNSIGNED NOT NULL,
  `period_number` INT UNSIGNED NOT NULL,
  `start_at_utc` DATETIME(3) NOT NULL,
  `end_at_utc` DATETIME(3) NOT NULL,
  `payment_id` BIGINT UNSIGNED NULL,
  `period_state` ENUM('PENDING','PAID','FAILED','CANCELED') NOT NULL DEFAULT 'PENDING',
  CHECK (`end_at_utc`>`start_at_utc`),
  UNIQUE KEY `uq_subscription_period_number` (`subscription_id`,`period_number`),
  UNIQUE KEY `uq_subscription_period_payment` (`payment_id`),
  FOREIGN KEY (`subscription_id`) REFERENCES `subscriptions` (`subscription_id`),
  FOREIGN KEY (`payment_id`) REFERENCES `payment_transactions` (`payment_id`)
) ENGINE=InnoDB;

CREATE TABLE `refund_transactions` (
  `refund_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `payment_id` BIGINT UNSIGNED NOT NULL,
  `provider_name` VARCHAR(70) NOT NULL,
  `provider_refund_ref` VARCHAR(255) NOT NULL,
  `refund_amount_minor_units` BIGINT UNSIGNED NOT NULL,
  `refund_status` ENUM('PENDING','SUCCEEDED','FAILED') NOT NULL,
  `reason` VARCHAR(700) NULL,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  CHECK (`refund_amount_minor_units`>0),
  UNIQUE KEY `uq_provider_refund_ref` (`provider_name`,`provider_refund_ref`),
  FOREIGN KEY (`payment_id`) REFERENCES `payment_transactions` (`payment_id`)
) ENGINE=InnoDB;

-- Paid access is a separate verified grant, NOT inferred from checkout UI.
-- For recurring access, source is a subscription; for one-time access, payment.
CREATE TABLE `paid_entitlements` (
  `entitlement_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `subscription_id` BIGINT UNSIGNED NULL,
  `one_time_payment_id` BIGINT UNSIGNED NULL,
  `entitlement_code` VARCHAR(100) NOT NULL DEFAULT 'PERSONALIZED_RECOMMENDATIONS',
  `entitlement_status` ENUM('PENDING','ACTIVE','EXPIRED','REVOKED') NOT NULL,
  `starts_at_utc` DATETIME(3) NOT NULL,
  `ends_at_utc` DATETIME(3) NULL,
  `created_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  CHECK ((`subscription_id` IS NOT NULL AND `one_time_payment_id` IS NULL)
      OR (`subscription_id` IS NULL AND `one_time_payment_id` IS NOT NULL)),
  CHECK (`ends_at_utc` IS NULL OR `ends_at_utc`>`starts_at_utc`),
  INDEX `ix_entitlement_access_window` (`entitlement_status`,`starts_at_utc`,`ends_at_utc`),
  FOREIGN KEY (`subscription_id`) REFERENCES `subscriptions` (`subscription_id`),
  FOREIGN KEY (`one_time_payment_id`) REFERENCES `payment_transactions` (`payment_id`)
) ENGINE=InnoDB;

-- Provenance: which trusted provider event produced/changed an entitlement.
CREATE TABLE `entitlement_provider_events` (
  `entitlement_id` BIGINT UNSIGNED NOT NULL,
  `provider_event_id` BIGINT UNSIGNED NOT NULL,
  `effect_kind` ENUM('ACTIVATE','EXTEND','REVOKE','EXPIRE','NO_CHANGE') NOT NULL,
  `recorded_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`entitlement_id`,`provider_event_id`),
  FOREIGN KEY (`entitlement_id`) REFERENCES `paid_entitlements` (`entitlement_id`),
  FOREIGN KEY (`provider_event_id`) REFERENCES `payment_provider_events` (`provider_event_id`)
) ENGINE=InnoDB;

-- Defensible audit of the three separate access gates:
-- verified paid access + active consent + sufficient verified history.
CREATE TABLE `recommendation_access_checks` (
  `access_check_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `readiness_evaluation_id` BIGINT UNSIGNED NOT NULL,
  `consent_id` BIGINT UNSIGNED NULL,
  `entitlement_id` BIGINT UNSIGNED NULL,
  `access_allowed` BOOLEAN NOT NULL,
  `decision_code` ENUM('ALLOWED','NO_ENTITLEMENT','NO_CONSENT','INSUFFICIENT_HISTORY','TYPE_NOT_READY') NOT NULL,
  `checked_at_utc` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  FOREIGN KEY (`readiness_evaluation_id`)
    REFERENCES `recommendation_readiness_evaluations` (`readiness_evaluation_id`),
  FOREIGN KEY (`consent_id`) REFERENCES `personalization_consents` (`consent_id`),
  FOREIGN KEY (`entitlement_id`) REFERENCES `paid_entitlements` (`entitlement_id`)
) ENGINE=InnoDB;

-- =========================================================
-- J. OPTIONAL NORMALIZED, READ-ONLY REPORTING VIEWS
-- =========================================================
-- Use the task's MAIN deadline and importance for every executable unit.
-- The AVL index in the application consumes this view's ordered task keys.
CREATE OR REPLACE VIEW `v_executable_task_deadlines` AS
SELECT u.task_id,
       m.user_id,
       m.main_task_id,
       m.subject_id,
       COALESCE(u.subtask_title,m.title) AS display_title,
       COALESCE(u.task_type_id,m.task_type_id) AS task_type_id,
       CASE WHEN typ.task_type_code='OTHER'
            THEN COALESCE(u.other_task_type_name,m.other_task_type_name,'Other')
            ELSE typ.task_type_name END AS display_task_type,
       m.deadline_at_utc,
       m.importance,
       u.remaining_focus_minutes,
       u.difficulty,
       u.splitting_allowed,
       u.progress_state
FROM `executable_tasks` AS u
JOIN `main_tasks` AS m ON m.main_task_id=u.main_task_id
JOIN `academic_task_types` AS typ
  ON typ.task_type_id=COALESCE(u.task_type_id,m.task_type_id)
WHERE m.deleted_at_utc IS NULL;

-- The factual period review should use completed/verified logs and real
-- schedule/ledger records; elapsed time alone does not prove learning gains.
CREATE OR REPLACE VIEW `v_verified_work_log_details` AS
SELECT l.work_log_id,
       s.session_id,
       s.task_id,
       m.user_id,
       l.actual_study_minutes,
       l.actual_break_minutes,
       l.outcome,
       l.remaining_work_minutes_after,
       l.recorded_at_utc
FROM `work_logs` AS l
JOIN `work_sessions` AS s ON s.session_id=l.session_id
JOIN `executable_tasks` AS u ON u.task_id=s.task_id
JOIN `main_tasks` AS m ON m.main_task_id=u.main_task_id
WHERE l.verification_state='VERIFIED';

-- Current consent is the latest explicit Yes/No answer per account.
-- A user who never answered has FALSE, not assumed consent.
CREATE OR REPLACE VIEW `v_current_personalization_consent` AS
SELECT usr.user_id,
       COALESCE(latest.consent_granted,FALSE) AS personalization_consent,
       latest.consent_id AS most_recent_consent_id,
       latest.decided_at_utc AS last_consent_change_at_utc
FROM `users` AS usr
LEFT JOIN (
  SELECT consent_id,user_id,consent_granted,decided_at_utc,
         ROW_NUMBER() OVER (PARTITION BY user_id
                            ORDER BY decided_at_utc DESC,consent_id DESC) AS rn
  FROM `personalization_consents`
) AS latest ON latest.user_id=usr.user_id AND latest.rn=1;

-- IMPORTANT APP CHECKS (cannot be guaranteed by FKs alone):
-- * Type 8 (Other) requires a custom label; the CHECK constraints enforce
--   explicit choices. Subtasks without an override inherit the main type.
-- * User-owned subjects, task IDs, dependencies, and scenarios must all belong
--   to the same account; avoid cross-account references in service logic.
-- * No graph dependency cycles; no overlapping intervals; no unsplittable
--   task fragmentation; no duplicate reserve consumption; no work after deadlines
--   presented as on-time; revalidate stale schedule proposals before approval.
-- * Current consent Yes must be present; paid subscription + sufficient history
--   are independently checked by the backend before personal recommendations.
-- * Never invent a daily cap or accept manually entered focus windows.
-- * Actual study effort is distinct from original estimates and task completion.
-- * The custom AVL Tree, Max Heap, and Directed Graph are in-memory DSA code,
--   not SQL table names; DSA and performance tests are part of PDSA evidence.
-- * Do not hard-code subscription prices or grant access from browser redirects.

-- Phase 21: explicit postponement evidence.
CREATE TABLE `task_postponement_events` (
  `postponement_event_id` BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  `approved_block_id` BIGINT UNSIGNED NOT NULL,
  `event_at_utc` DATETIME(3) NOT NULL,
  UNIQUE KEY `uq_postponement_block` (`approved_block_id`),
  FOREIGN KEY (`approved_block_id`) REFERENCES `approved_schedule_blocks` (`approved_block_id`)
) ENGINE=InnoDB;

CREATE TABLE `recommendation_postponement_evidence` (
  `recommendation_id` BIGINT UNSIGNED NOT NULL,
  `postponement_event_id` BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (`recommendation_id`, `postponement_event_id`),
  FOREIGN KEY (`recommendation_id`) REFERENCES `recommendations` (`recommendation_id`),
  FOREIGN KEY (`postponement_event_id`) REFERENCES `task_postponement_events` (`postponement_event_id`)
) ENGINE=InnoDB;

-- End of final normalized StudyWise database schema.
