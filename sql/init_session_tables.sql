-- ============================================================
-- 会话与记忆相关表
-- sessions：会话列表
-- short_term_messages 增加 session_id 列（复用现有对话历史表）
-- ============================================================

USE travel_rag;

CREATE TABLE IF NOT EXISTS sessions (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '主键，会话ID',
    session_title VARCHAR(100) NOT NULL DEFAULT '新会话' COMMENT '会话标题',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='会话';
