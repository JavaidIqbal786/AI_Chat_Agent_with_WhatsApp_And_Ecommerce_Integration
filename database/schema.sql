-- =============================================================
-- database/schema.sql — MySQL 8.0 Schema for AI Chat Agent
--
-- Purpose:
--   1) Create a MySQL-first schema aligned with SQLAlchemy models.
--   2) Add strong constraints and practical indexes for reporting/demo.
--   3) Provide supervisor-friendly reporting views.
--
-- Usage:
--   mysql -u root -p < database/schema.sql
-- =============================================================

CREATE DATABASE IF NOT EXISTS ai_chat_agent
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE ai_chat_agent;

SET NAMES utf8mb4;


-- =============================================================
-- TABLE: users
-- Google-authenticated users.
-- =============================================================
CREATE TABLE IF NOT EXISTS users (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    google_id VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL,
    name VARCHAR(255) NOT NULL,
    profile_picture TEXT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    last_login DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    is_premium TINYINT(1) NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    UNIQUE KEY uq_users_google_id (google_id),
    UNIQUE KEY uq_users_email (email),
    KEY idx_users_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- =============================================================
-- TABLE: messages
-- All user/assistant chat messages.
-- =============================================================
CREATE TABLE IF NOT EXISTS messages (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    role ENUM('user', 'assistant') NOT NULL,
    content LONGTEXT NOT NULL,
    timestamp DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    session_id CHAR(36) NULL,
    PRIMARY KEY (id),
    KEY idx_messages_user_time (user_id, timestamp),
    KEY idx_messages_user_session_time (user_id, session_id, timestamp),
    CONSTRAINT fk_messages_user
        FOREIGN KEY (user_id) REFERENCES users(id)
        ON DELETE CASCADE
        ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- =============================================================
-- TABLE: daily_usage
-- Per-user daily message usage for free-tier limits.
-- =============================================================
CREATE TABLE IF NOT EXISTS daily_usage (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    `date` DATE NOT NULL,
    message_count INT UNSIGNED NOT NULL DEFAULT 0,
    reset_at DATETIME(6) NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_daily_usage_user_date (user_id, `date`),
    KEY idx_daily_usage_date (`date`),
    CONSTRAINT fk_daily_usage_user
        FOREIGN KEY (user_id) REFERENCES users(id)
        ON DELETE CASCADE
        ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- =============================================================
-- TABLE: whatsapp_settings
-- Encrypted WhatsApp configuration (1 row per user).
-- =============================================================
CREATE TABLE IF NOT EXISTS whatsapp_settings (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    phone_number VARCHAR(20) NOT NULL,
    api_key_encrypted TEXT NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 0,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_whatsapp_settings_user_id (user_id),
    CONSTRAINT fk_whatsapp_settings_user
        FOREIGN KEY (user_id) REFERENCES users(id)
        ON DELETE CASCADE
        ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- =============================================================
-- TABLE: ecommerce_settings
-- Encrypted store integration configuration (1 row per user).
-- =============================================================
CREATE TABLE IF NOT EXISTS ecommerce_settings (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    store_type ENUM('shopify', 'woocommerce', 'other') NOT NULL,
    store_url VARCHAR(500) NOT NULL,
    api_key_encrypted TEXT NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 0,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_ecommerce_settings_user_id (user_id),
    KEY idx_ecommerce_settings_store_type (store_type),
    CONSTRAINT fk_ecommerce_settings_user
        FOREIGN KEY (user_id) REFERENCES users(id)
        ON DELETE CASCADE
        ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- =============================================================
-- REPORTING VIEWS (for demos/supervisor walk-through)
-- =============================================================

CREATE OR REPLACE VIEW v_user_message_stats AS
SELECT
    u.id AS user_id,
    u.email,
    u.name,
    COUNT(m.id) AS total_messages,
    SUM(CASE WHEN m.role = 'user' THEN 1 ELSE 0 END) AS user_messages,
    SUM(CASE WHEN m.role = 'assistant' THEN 1 ELSE 0 END) AS assistant_messages,
    MAX(m.timestamp) AS last_message_at
FROM users u
LEFT JOIN messages m ON m.user_id = u.id
GROUP BY u.id, u.email, u.name;

CREATE OR REPLACE VIEW v_daily_usage_overview AS
SELECT
    du.`date`,
    du.user_id,
    u.email,
    u.name,
    du.message_count,
    u.is_premium
FROM daily_usage du
INNER JOIN users u ON u.id = du.user_id;
