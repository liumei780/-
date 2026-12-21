-- =====================================================================
-- 初始化账号与授权（在主库首次启动时执行，随 binlog 复制到从库）
-- =====================================================================
SET NAMES utf8mb4;

-- MySQL 8.4 对不存在的库执行 GRANT 会报 1049，先创建库（表结构由 V001 建立）
CREATE DATABASE IF NOT EXISTS daily_shop
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'shop'@'%' IDENTIFIED BY 'CHANGE_ME_BEFORE_USE';
CREATE USER IF NOT EXISTS 'repl'@'%' IDENTIFIED BY 'CHANGE_ME_BEFORE_USE';
CREATE USER IF NOT EXISTS 'analytics_ro'@'%' IDENTIFIED BY 'CHANGE_ME_BEFORE_USE';

GRANT ALL PRIVILEGES ON daily_shop.* TO 'shop'@'%';
GRANT REPLICATION CLIENT ON *.* TO 'shop'@'%';

GRANT REPLICATION SLAVE, REPLICATION CLIENT ON *.* TO 'repl'@'%';

-- 运营 AI 助手使用只读账号，仅可读取统计所需列
GRANT SELECT (id, source, subject_key, item_key, category_key,
              event_type, event_at, batch_id, event_key)
  ON daily_shop.behavior_event TO 'analytics_ro'@'%';

FLUSH PRIVILEGES;
