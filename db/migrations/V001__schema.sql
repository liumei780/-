-- =====================================================================
-- 日常优选 · 日用百货店订单管理与购物行为分析系统
-- V001 核心表结构（MySQL 8.4 / InnoDB / utf8mb4）
-- 时间统一以 UTC 写入 DATETIME(3)，界面按北京时间展示。
-- 核心业务表共 13 张：
--   role, app_user, category, product, inventory, stock_movement,
--   cart, cart_item, shop_order, order_item, order_status_history,
--   import_batch, behavior_event
-- =====================================================================

SET NAMES utf8mb4;
SET time_zone = '+00:00';

CREATE DATABASE IF NOT EXISTS daily_shop
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

USE daily_shop;

-- 1. 角色 ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS role (
  id          BIGINT       NOT NULL AUTO_INCREMENT,
  code        VARCHAR(20)  NOT NULL COMMENT 'BUYER / CLERK / OPS',
  name        VARCHAR(50)  NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_role_code (code),
  CONSTRAINT ck_role_code CHECK (code IN ('BUYER','CLERK','OPS'))
) ENGINE=InnoDB COMMENT='角色';

-- 2. 账号 ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_user (
  id            BIGINT       NOT NULL AUTO_INCREMENT,
  login_name    VARCHAR(64)  NOT NULL,
  password_hash VARCHAR(100) NOT NULL COMMENT '仅存 BCrypt 摘要',
  role_id       BIGINT       NOT NULL,
  enabled       TINYINT(1)   NOT NULL DEFAULT 1,
  created_at    DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_user_login (login_name),
  KEY idx_user_role (role_id),
  CONSTRAINT fk_user_role FOREIGN KEY (role_id) REFERENCES role (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='账号';

-- 3. 类目 ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS category (
  id   BIGINT      NOT NULL AUTO_INCREMENT,
  code VARCHAR(32) NOT NULL,
  name VARCHAR(64) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_category_code (code)
) ENGINE=InnoDB COMMENT='商品类目';

-- 4. 商品 ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS product (
  id          BIGINT        NOT NULL AUTO_INCREMENT,
  sku         VARCHAR(32)   NOT NULL,
  category_id BIGINT        NOT NULL,
  name        VARCHAR(128)  NOT NULL,
  price       DECIMAL(12,2) NOT NULL,
  active      TINYINT(1)    NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uk_product_sku (sku),
  KEY idx_product_category_active (category_id, active, id),
  CONSTRAINT ck_product_price CHECK (price >= 0),
  CONSTRAINT fk_product_category FOREIGN KEY (category_id) REFERENCES category (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='商品';

-- 5. 库存（每个商品一条） ------------------------------------------------
CREATE TABLE IF NOT EXISTS inventory (
  product_id BIGINT      NOT NULL,
  available  INT         NOT NULL,
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
                         ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (product_id),
  CONSTRAINT ck_inventory_available CHECK (available >= 0),
  CONSTRAINT fk_inventory_product FOREIGN KEY (product_id) REFERENCES product (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='库存余额';

-- 6. 购物车（每个买家一条长期购物车） ------------------------------------
CREATE TABLE IF NOT EXISTS cart (
  id         BIGINT      NOT NULL AUTO_INCREMENT,
  buyer_id   BIGINT      NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_cart_buyer (buyer_id),
  CONSTRAINT fk_cart_buyer FOREIGN KEY (buyer_id) REFERENCES app_user (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='购物车';

-- 7. 购物车行 -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS cart_item (
  id         BIGINT      NOT NULL AUTO_INCREMENT,
  cart_id    BIGINT      NOT NULL,
  product_id BIGINT      NOT NULL,
  qty        INT         NOT NULL,
  version    INT         NOT NULL DEFAULT 0,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
                         ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_cart_item (cart_id, product_id),
  KEY idx_cart_item_product (product_id),
  CONSTRAINT ck_cart_item_qty CHECK (qty > 0),
  CONSTRAINT ck_cart_item_version CHECK (version >= 0),
  CONSTRAINT fk_cart_item_cart FOREIGN KEY (cart_id) REFERENCES cart (id)
    ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT fk_cart_item_product FOREIGN KEY (product_id) REFERENCES product (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='购物车行';

-- 8. 订单 ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS shop_order (
  id           BIGINT        NOT NULL AUTO_INCREMENT,
  buyer_id     BIGINT        NOT NULL,
  request_key  VARCHAR(64)   NOT NULL,
  request_hash CHAR(64)      NOT NULL COMMENT 'items 规范数组的 SHA-256',
  status       VARCHAR(16)   NOT NULL DEFAULT 'PENDING',
  total_amount DECIMAL(12,2) NOT NULL,
  created_at   DATETIME(3)   NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_order_buyer_request (buyer_id, request_key),
  KEY idx_order_buyer_created (buyer_id, created_at, id),
  KEY idx_order_status_created (status, created_at, id),
  CONSTRAINT ck_order_status CHECK (status IN ('PENDING','COMPLETED','CANCELLED')),
  CONSTRAINT ck_order_amount CHECK (total_amount >= 0),
  CONSTRAINT fk_order_buyer FOREIGN KEY (buyer_id) REFERENCES app_user (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='订单';

-- 9. 订单行（价格与名称快照） --------------------------------------------
CREATE TABLE IF NOT EXISTS order_item (
  id            BIGINT        NOT NULL AUTO_INCREMENT,
  order_id      BIGINT        NOT NULL,
  product_id    BIGINT        NOT NULL,
  sku_snapshot  VARCHAR(32)   NOT NULL,
  name_snapshot VARCHAR(128)  NOT NULL,
  unit_price    DECIMAL(12,2) NOT NULL,
  qty           INT           NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_order_item (order_id, product_id),
  KEY idx_order_item_product (product_id),
  CONSTRAINT ck_order_item_price CHECK (unit_price >= 0),
  CONSTRAINT ck_order_item_qty CHECK (qty > 0),
  CONSTRAINT fk_order_item_order FOREIGN KEY (order_id) REFERENCES shop_order (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_order_item_product FOREIGN KEY (product_id) REFERENCES product (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='订单行快照';

-- 10. 库存流水 ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS stock_movement (
  id            BIGINT       NOT NULL AUTO_INCREMENT,
  product_id    BIGINT       NOT NULL,
  order_id      BIGINT       NULL,
  actor_id      BIGINT       NOT NULL,
  kind          VARCHAR(24)  NOT NULL,
  delta         INT          NOT NULL,
  balance_after INT          NOT NULL,
  reason        VARCHAR(255) NULL,
  op_key        VARCHAR(128) NOT NULL,
  created_at    DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_movement_op_key (op_key),
  KEY idx_movement_product (product_id, id),
  KEY idx_movement_order (order_id),
  CONSTRAINT ck_movement_kind CHECK (kind IN ('INIT','RESTOCK','ORDER_DEDUCT','CANCEL_RETURN')),
  CONSTRAINT ck_movement_delta CHECK (delta <> 0),
  CONSTRAINT ck_movement_balance CHECK (balance_after >= 0),
  CONSTRAINT fk_movement_product FOREIGN KEY (product_id) REFERENCES product (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_movement_order FOREIGN KEY (order_id) REFERENCES shop_order (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_movement_actor FOREIGN KEY (actor_id) REFERENCES app_user (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='库存变动流水';

-- 11. 订单状态历史 ------------------------------------------------------
CREATE TABLE IF NOT EXISTS order_status_history (
  id          BIGINT      NOT NULL AUTO_INCREMENT,
  order_id    BIGINT      NOT NULL,
  from_status VARCHAR(16) NULL,
  to_status   VARCHAR(16) NOT NULL,
  actor_id    BIGINT      NOT NULL,
  created_at  DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_status_history_order_to (order_id, to_status),
  KEY idx_status_history_actor (actor_id),
  CONSTRAINT ck_status_history_to CHECK (to_status IN ('PENDING','COMPLETED','CANCELLED')),
  CONSTRAINT ck_status_history_from CHECK (from_status IS NULL OR from_status IN ('PENDING','COMPLETED','CANCELLED')),
  CONSTRAINT fk_status_history_order FOREIGN KEY (order_id) REFERENCES shop_order (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_status_history_actor FOREIGN KEY (actor_id) REFERENCES app_user (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='订单状态历史';

-- 12. 导入批次 ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS import_batch (
  id              BIGINT      NOT NULL AUTO_INCREMENT,
  batch_key       CHAR(64)    NOT NULL COMMENT '文件摘要+种子+规则版本的 SHA-256',
  source          VARCHAR(16) NOT NULL,
  file_sha256     CHAR(64)    NOT NULL,
  seed            BIGINT      NOT NULL,
  rule_version    VARCHAR(32) NOT NULL,
  status          VARCHAR(16) NOT NULL,
  read_count      BIGINT      NOT NULL DEFAULT 0,
  reject_count    BIGINT      NOT NULL DEFAULT 0,
  published_count BIGINT      NOT NULL DEFAULT 0,
  started_at      DATETIME(3) NULL,
  finished_at     DATETIME(3) NULL,
  error           TEXT        NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_import_batch_key (batch_key),
  KEY idx_import_status (status, id),
  CONSTRAINT ck_import_source CHECK (source IN ('TIANCHI','LIVE')),
  CONSTRAINT ck_import_status CHECK (status IN ('RUNNING','SUCCESS','FAILED'))
) ENGINE=InnoDB COMMENT='历史数据导入批次';

-- 13. 行为事件 ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS behavior_event (
  id           BIGINT       NOT NULL AUTO_INCREMENT,
  source       VARCHAR(16)  NOT NULL,
  subject_key  VARCHAR(64)  NOT NULL COMMENT '用户标识',
  item_key     VARCHAR(64)  NULL     COMMENT '商品标识',
  category_key VARCHAR(64)  NULL     COMMENT '类目标识',
  event_type   VARCHAR(8)   NOT NULL,
  event_at     DATETIME(3)  NOT NULL,
  batch_id     BIGINT       NULL,
  event_key    VARCHAR(128) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_behavior_source_event (source, event_key),
  KEY idx_behavior_user_time (source, subject_key, event_at, id),
  KEY idx_behavior_category_time (source, category_key, event_at, id),
  KEY idx_behavior_source_time (source, event_at, id),
  KEY idx_behavior_type_time (source, event_type, event_at),
  KEY idx_behavior_batch (batch_id),
  CONSTRAINT ck_behavior_source CHECK (source IN ('TIANCHI','LIVE')),
  CONSTRAINT ck_behavior_type CHECK (event_type IN ('pv','fav','cart','buy')),
  CONSTRAINT ck_behavior_batch_source CHECK (
    (source = 'TIANCHI' AND batch_id IS NOT NULL) OR
    (source = 'LIVE'    AND batch_id IS NULL)
  ),
  CONSTRAINT fk_behavior_batch FOREIGN KEY (batch_id) REFERENCES import_batch (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='用户行为事件（历史+实时）';

-- ---------------------------------------------------------------------
-- 辅助表：导入暂存区（不计入 13 张核心表）
-- 发布事务内由暂存区写入 behavior_event，成功后清空该批次。
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS behavior_stage (
  id            BIGINT      NOT NULL AUTO_INCREMENT,
  batch_id      BIGINT      NOT NULL,
  row_no        BIGINT      NOT NULL COMMENT '源文件原始行号',
  user_id       BIGINT      NOT NULL,
  item_id       BIGINT      NOT NULL,
  category_id   BIGINT      NOT NULL,
  behavior_type VARCHAR(8)  NOT NULL,
  unix_ts       BIGINT      NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_stage_batch_row (batch_id, row_no),
  KEY idx_stage_batch (batch_id)
) ENGINE=InnoDB COMMENT='历史数据导入暂存区（辅助表）';
