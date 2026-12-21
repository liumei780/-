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

-- =====================================================================
-- V002 演示种子数据
-- 演示店：日常优选
-- 演示口令统一为 Passw0rd!（库内只存 BCrypt 摘要）
--   buyer_a / buyer_b / clerk / ops
-- 商品主键固定为 1/2/3，SKU=S1/S2/S3，初始库存 1/10/0。
-- S3 初始可用量为 0，首次补货时再写正数流水（零库存建档不写变动）。
-- 脚本只在空库初始化时执行一次，重启不会重置订单或重复写种子。
-- =====================================================================

SET NAMES utf8mb4;
SET time_zone = '+00:00';
USE daily_shop;

INSERT INTO role (id, code, name) VALUES
  (1, 'BUYER', '买家'),
  (2, 'CLERK', '店员'),
  (3, 'OPS',   '运营');

INSERT INTO app_user (id, login_name, password_hash, role_id, enabled) VALUES
  (1, 'buyer_a', '$2b$10$JJDpzK32aIxwg7PUPJPegOEghIco9r0pKgIiIv9vNXlbZORPpdBdO', 1, 1),
  (2, 'buyer_b', '$2b$10$JJDpzK32aIxwg7PUPJPegOEghIco9r0pKgIiIv9vNXlbZORPpdBdO', 1, 1),
  (3, 'clerk',   '$2b$10$JJDpzK32aIxwg7PUPJPegOEghIco9r0pKgIiIv9vNXlbZORPpdBdO', 2, 1),
  (4, 'ops',     '$2b$10$JJDpzK32aIxwg7PUPJPegOEghIco9r0pKgIiIv9vNXlbZORPpdBdO', 3, 1);

INSERT INTO category (id, code, name) VALUES
  (1, 'PAPER',   '纸品'),
  (2, 'CLEAN',   '清洁用品'),
  (3, 'STORAGE', '收纳用品');

INSERT INTO product (id, sku, category_id, name, price, active) VALUES
  (1, 'S1', 1, '抽纸',   9.90, 1),
  (2, 'S2', 2, '洗衣液', 39.90, 1),
  (3, 'S3', 3, '收纳盒', 19.90, 1);

INSERT INTO inventory (product_id, available) VALUES
  (1, 1),
  (2, 10),
  (3, 0);

-- 正数初始库存生成 INIT 流水；S3 为 0，不写变动。
INSERT INTO stock_movement
  (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key)
VALUES
  (1, NULL, 4, 'INIT', 1,  1,  '演示种子初始入库', 'INIT:1'),
  (2, NULL, 4, 'INIT', 10, 10, '演示种子初始入库', 'INIT:2');

INSERT INTO cart (id, buyer_id) VALUES
  (1, 1),
  (2, 2);

-- 加购请求幂等辅助表（不计入 13 张核心业务表）
-- 记录 buyer_id + request_key 对应的规范化载荷（product_id, qty），
-- 用于区分同键重放与同键异载荷；与购物车合并、cart 行为事件同事务写入。
USE daily_shop;

CREATE TABLE IF NOT EXISTS cart_add_request (
  id          BIGINT      NOT NULL AUTO_INCREMENT,
  buyer_id    BIGINT      NOT NULL,
  request_key VARCHAR(64) NOT NULL,
  product_id  BIGINT      NOT NULL,
  qty         INT         NOT NULL,
  created_at  DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_cart_add_buyer_key (buyer_id, request_key),
  KEY idx_cart_add_product (product_id),
  CONSTRAINT ck_cart_add_qty CHECK (qty > 0 AND qty <= 999),
  CONSTRAINT fk_cart_add_buyer FOREIGN KEY (buyer_id) REFERENCES app_user (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_cart_add_product FOREIGN KEY (product_id) REFERENCES product (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='加购请求幂等辅助表';

-- V005 商品图片/规格/单位与订单行快照字段（增量）
SET NAMES utf8mb4;
USE daily_shop;
ALTER TABLE product
  ADD COLUMN image_path VARCHAR(255) NULL COMMENT '商品图片相对路径',
  ADD COLUMN spec VARCHAR(128) NULL COMMENT '规格',
  ADD COLUMN unit VARCHAR(16) NULL COMMENT '计价单位';
ALTER TABLE order_item
  ADD COLUMN spec_snapshot VARCHAR(128) NULL COMMENT '规格快照',
  ADD COLUMN unit_snapshot VARCHAR(16) NULL COMMENT '单位快照',
  ADD COLUMN image_path_snapshot VARCHAR(255) NULL COMMENT '图片路径快照';

-- V006 八类 48 款商品目录（保留原 1-3 号商品、价格、实验库存）
SET NAMES utf8mb4;
USE daily_shop;
INSERT IGNORE INTO category (id, code, name) VALUES (1, 'PAPER', '纸品');
INSERT IGNORE INTO category (id, code, name) VALUES (2, 'CLEAN', '清洁用品');
INSERT IGNORE INTO category (id, code, name) VALUES (3, 'STORAGE', '收纳用品');
INSERT IGNORE INTO category (id, code, name) VALUES (4, 'CARE', '个人护理');
INSERT IGNORE INTO category (id, code, name) VALUES (5, 'KITCHEN', '厨房用品');
INSERT IGNORE INTO category (id, code, name) VALUES (6, 'BATH', '洗浴用品');
INSERT IGNORE INTO category (id, code, name) VALUES (7, 'TABLEWARE', '餐饮器具');
INSERT IGNORE INTO category (id, code, name) VALUES (8, 'HOME', '居家日用');
UPDATE product SET image_path='/images/products/paper/tissue-01.webp', spec='3层 120抽×6包', unit='提' WHERE id=1;
UPDATE product SET image_path='/images/products/clean/laundry-01.webp', spec='2kg 家庭装', unit='瓶' WHERE id=2;
UPDATE product SET image_path='/images/products/storage/box-01.webp', spec='中号 28L 带盖', unit='个' WHERE id=3;
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (4, 'S4', 1, '卷纸', 24.90, 1, '/images/products/paper/roll-01.webp', '4层 10卷装', '提');
INSERT IGNORE INTO inventory (product_id, available) VALUES (4, 60);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (4, NULL, 4, 'INIT', 60, 60, '初始入库', 'INIT:4');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (5, 'S5', 1, '厨房纸', 16.90, 1, '/images/products/paper/kitchen-towel-01.webp', '2卷 吸油吸水', '提');
INSERT IGNORE INTO inventory (product_id, available) VALUES (5, 45);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (5, NULL, 4, 'INIT', 45, 45, '初始入库', 'INIT:5');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (6, 'S6', 1, '手帕纸', 9.90, 1, '/images/products/paper/pocket-tissue-01.webp', '10包便携装', '条');
INSERT IGNORE INTO inventory (product_id, available) VALUES (6, 80);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (6, NULL, 4, 'INIT', 80, 80, '初始入库', 'INIT:6');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (7, 'S7', 1, '湿厕纸', 19.90, 1, '/images/products/paper/flushable-wipe-01.webp', '80抽×3包', '组');
INSERT IGNORE INTO inventory (product_id, available) VALUES (7, 35);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (7, NULL, 4, 'INIT', 35, 35, '初始入库', 'INIT:7');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (8, 'S8', 1, '棉柔巾', 22.90, 1, '/images/products/paper/cotton-towel-01.webp', '100抽 加厚', '包');
INSERT IGNORE INTO inventory (product_id, available) VALUES (8, 50);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (8, NULL, 4, 'INIT', 50, 50, '初始入库', 'INIT:8');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (9, 'S9', 2, '洗洁精', 15.90, 1, '/images/products/clean/dish-soap-01.webp', '1.5kg 柠檬香', '瓶');
INSERT IGNORE INTO inventory (product_id, available) VALUES (9, 70);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (9, NULL, 4, 'INIT', 70, 70, '初始入库', 'INIT:9');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (10, 'S10', 2, '垃圾袋', 12.90, 1, '/images/products/clean/trash-bag-01.webp', '45×50cm 100只', '卷');
INSERT IGNORE INTO inventory (product_id, available) VALUES (10, 90);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (10, NULL, 4, 'INIT', 90, 90, '初始入库', 'INIT:10');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (11, 'S11', 2, '海绵擦', 8.90, 1, '/images/products/clean/sponge-01.webp', '5片装 双面', '包');
INSERT IGNORE INTO inventory (product_id, available) VALUES (11, 100);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (11, NULL, 4, 'INIT', 100, 100, '初始入库', 'INIT:11');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (12, 'S12', 2, '地板清洁剂', 29.90, 1, '/images/products/clean/floor-cleaner-01.webp', '1L 清新香型', '瓶');
INSERT IGNORE INTO inventory (product_id, available) VALUES (12, 40);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (12, NULL, 4, 'INIT', 40, 40, '初始入库', 'INIT:12');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (13, 'S13', 2, '衣物去渍笔', 18.90, 1, '/images/products/clean/stain-pen-01.webp', '20ml 便携', '支');
INSERT IGNORE INTO inventory (product_id, available) VALUES (13, 55);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (13, NULL, 4, 'INIT', 55, 55, '初始入库', 'INIT:13');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (14, 'S14', 3, '衣架', 29.90, 1, '/images/products/storage/hanger-01.webp', '10只装 防滑', '组');
INSERT IGNORE INTO inventory (product_id, available) VALUES (14, 65);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (14, NULL, 4, 'INIT', 65, 65, '初始入库', 'INIT:14');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (15, 'S15', 3, '挂钩', 9.90, 1, '/images/products/storage/hook-01.webp', '6只装 强力粘', '板');
INSERT IGNORE INTO inventory (product_id, available) VALUES (15, 85);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (15, NULL, 4, 'INIT', 85, 85, '初始入库', 'INIT:15');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (16, 'S16', 3, '密封袋', 14.90, 1, '/images/products/storage/zip-bag-01.webp', '中号 30只', '盒');
INSERT IGNORE INTO inventory (product_id, available) VALUES (16, 75);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (16, NULL, 4, 'INIT', 75, 75, '初始入库', 'INIT:16');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (17, 'S17', 3, '抽屉分隔板', 25.90, 1, '/images/products/storage/drawer-divider-01.webp', '4片组合', '套');
INSERT IGNORE INTO inventory (product_id, available) VALUES (17, 30);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (17, NULL, 4, 'INIT', 30, 30, '初始入库', 'INIT:17');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (18, 'S18', 3, '脏衣篮', 49.90, 1, '/images/products/storage/laundry-basket-01.webp', '55L 可折叠', '个');
INSERT IGNORE INTO inventory (product_id, available) VALUES (18, 22);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (18, NULL, 4, 'INIT', 22, 22, '初始入库', 'INIT:18');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (19, 'S19', 4, '牙刷', 12.90, 1, '/images/products/care/toothbrush-01.webp', '4支装 软毛', '组');
INSERT IGNORE INTO inventory (product_id, available) VALUES (19, 95);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (19, NULL, 4, 'INIT', 95, 95, '初始入库', 'INIT:19');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (20, 'S20', 4, '牙膏', 19.90, 1, '/images/products/care/toothpaste-01.webp', '120g 清新薄荷', '支');
INSERT IGNORE INTO inventory (product_id, available) VALUES (20, 70);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (20, NULL, 4, 'INIT', 70, 70, '初始入库', 'INIT:20');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (21, 'S21', 4, '漱口水', 24.90, 1, '/images/products/care/mouthwash-01.webp', '500ml 清新', '瓶');
INSERT IGNORE INTO inventory (product_id, available) VALUES (21, 48);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (21, NULL, 4, 'INIT', 48, 48, '初始入库', 'INIT:21');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (22, 'S22', 4, '牙线棒', 15.90, 1, '/images/products/care/floss-01.webp', '50支装', '盒');
INSERT IGNORE INTO inventory (product_id, available) VALUES (22, 66);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (22, NULL, 4, 'INIT', 66, 66, '初始入库', 'INIT:22');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (23, 'S23', 4, '梳子', 16.90, 1, '/images/products/care/comb-01.webp', '气垫按摩款', '把');
INSERT IGNORE INTO inventory (product_id, available) VALUES (23, 44);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (23, NULL, 4, 'INIT', 44, 44, '初始入库', 'INIT:23');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (24, 'S24', 4, '指甲剪', 14.90, 1, '/images/products/care/nail-clipper-01.webp', '不锈钢 便携', '个');
INSERT IGNORE INTO inventory (product_id, available) VALUES (24, 78);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (24, NULL, 4, 'INIT', 78, 78, '初始入库', 'INIT:24');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (25, 'S25', 5, '砧板', 59.90, 1, '/images/products/kitchen/cutting-board-01.webp', '中号 抗菌款', '块');
INSERT IGNORE INTO inventory (product_id, available) VALUES (25, 26);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (25, NULL, 4, 'INIT', 26, 26, '初始入库', 'INIT:25');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (26, 'S26', 5, '锅铲', 29.90, 1, '/images/products/kitchen/spatula-01.webp', '硅胶 耐高温', '把');
INSERT IGNORE INTO inventory (product_id, available) VALUES (26, 37);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (26, NULL, 4, 'INIT', 37, 37, '初始入库', 'INIT:26');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (27, 'S27', 5, '削皮器', 12.90, 1, '/images/products/kitchen/peeler-01.webp', '不锈钢 多功能', '个');
INSERT IGNORE INTO inventory (product_id, available) VALUES (27, 88);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (27, NULL, 4, 'INIT', 88, 88, '初始入库', 'INIT:27');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (28, 'S28', 5, '保鲜膜', 18.90, 1, '/images/products/kitchen/cling-film-01.webp', '30cm×60m', '卷');
INSERT IGNORE INTO inventory (product_id, available) VALUES (28, 52);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (28, NULL, 4, 'INIT', 52, 52, '初始入库', 'INIT:28');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (29, 'S29', 5, '隔热手套', 22.90, 1, '/images/products/kitchen/oven-mitt-01.webp', '加厚 防烫', '副');
INSERT IGNORE INTO inventory (product_id, available) VALUES (29, 41);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (29, NULL, 4, 'INIT', 41, 41, '初始入库', 'INIT:29');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (30, 'S30', 5, '沥水篮', 26.90, 1, '/images/products/kitchen/drain-basket-01.webp', '双层 可折叠', '个');
INSERT IGNORE INTO inventory (product_id, available) VALUES (30, 33);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (30, NULL, 4, 'INIT', 33, 33, '初始入库', 'INIT:30');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (31, 'S31', 6, '毛巾', 24.90, 1, '/images/products/bath/towel-01.webp', '70×34cm 纯棉', '条');
INSERT IGNORE INTO inventory (product_id, available) VALUES (31, 64);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (31, NULL, 4, 'INIT', 64, 64, '初始入库', 'INIT:31');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (32, 'S32', 6, '浴巾', 59.90, 1, '/images/products/bath/bath-towel-01.webp', '70×140cm 加厚', '条');
INSERT IGNORE INTO inventory (product_id, available) VALUES (32, 28);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (32, NULL, 4, 'INIT', 28, 28, '初始入库', 'INIT:32');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (33, 'S33', 6, '洗发水', 49.90, 1, '/images/products/bath/shampoo-01.webp', '500ml 柔顺', '瓶');
INSERT IGNORE INTO inventory (product_id, available) VALUES (33, 46);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (33, NULL, 4, 'INIT', 46, 46, '初始入库', 'INIT:33');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (34, 'S34', 6, '沐浴露', 39.90, 1, '/images/products/bath/body-wash-01.webp', '500ml 清新', '瓶');
INSERT IGNORE INTO inventory (product_id, available) VALUES (34, 50);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (34, NULL, 4, 'INIT', 50, 50, '初始入库', 'INIT:34');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (35, 'S35', 6, '护发素', 45.90, 1, '/images/products/bath/conditioner-01.webp', '400ml 滋润', '瓶');
INSERT IGNORE INTO inventory (product_id, available) VALUES (35, 39);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (35, NULL, 4, 'INIT', 39, 39, '初始入库', 'INIT:35');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (36, 'S36', 6, '洗手液', 19.90, 1, '/images/products/bath/hand-soap-01.webp', '500ml 泡沫泵', '瓶');
INSERT IGNORE INTO inventory (product_id, available) VALUES (36, 72);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (36, NULL, 4, 'INIT', 72, 72, '初始入库', 'INIT:36');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (37, 'S37', 7, '玻璃杯', 19.90, 1, '/images/products/tableware/glass-01.webp', '350ml 耐热', '个');
INSERT IGNORE INTO inventory (product_id, available) VALUES (37, 68);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (37, NULL, 4, 'INIT', 68, 68, '初始入库', 'INIT:37');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (38, 'S38', 7, '饭盒', 39.90, 1, '/images/products/tableware/lunch-box-01.webp', '分格 1000ml', '个');
INSERT IGNORE INTO inventory (product_id, available) VALUES (38, 42);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (38, NULL, 4, 'INIT', 42, 42, '初始入库', 'INIT:38');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (39, 'S39', 7, '筷子', 16.90, 1, '/images/products/tableware/chopsticks-01.webp', '10双装 防滑', '组');
INSERT IGNORE INTO inventory (product_id, available) VALUES (39, 74);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (39, NULL, 4, 'INIT', 74, 74, '初始入库', 'INIT:39');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (40, 'S40', 7, '陶瓷碗', 29.90, 1, '/images/products/tableware/ceramic-bowl-01.webp', '4只装 4.5寸', '组');
INSERT IGNORE INTO inventory (product_id, available) VALUES (40, 36);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (40, NULL, 4, 'INIT', 36, 36, '初始入库', 'INIT:40');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (41, 'S41', 7, '陶瓷盘', 34.90, 1, '/images/products/tableware/ceramic-plate-01.webp', '2只装 8寸', '组');
INSERT IGNORE INTO inventory (product_id, available) VALUES (41, 31);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (41, NULL, 4, 'INIT', 31, 31, '初始入库', 'INIT:41');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (42, 'S42', 7, '保温杯', 89.90, 1, '/images/products/tableware/thermos-01.webp', '500ml 不锈钢', '个');
INSERT IGNORE INTO inventory (product_id, available) VALUES (42, 24);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (42, NULL, 4, 'INIT', 24, 24, '初始入库', 'INIT:42');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (43, 'S43', 8, '折叠伞', 39.90, 1, '/images/products/home/umbrella-01.webp', '晴雨两用', '把');
INSERT IGNORE INTO inventory (product_id, available) VALUES (43, 47);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (43, NULL, 4, 'INIT', 47, 47, '初始入库', 'INIT:43');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (44, 'S44', 8, '室内拖鞋', 29.90, 1, '/images/products/home/slippers-01.webp', '防滑 软底', '双');
INSERT IGNORE INTO inventory (product_id, available) VALUES (44, 58);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (44, NULL, 4, 'INIT', 58, 58, '初始入库', 'INIT:44');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (45, 'S45', 8, '门垫', 35.90, 1, '/images/products/home/door-mat-01.webp', '60×90cm 吸水', '块');
INSERT IGNORE INTO inventory (product_id, available) VALUES (45, 27);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (45, NULL, 4, 'INIT', 27, 27, '初始入库', 'INIT:45');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (46, 'S46', 8, '粘毛滚筒', 14.90, 1, '/images/products/home/lint-roller-01.webp', '可撕式 带替换', '个');
INSERT IGNORE INTO inventory (product_id, available) VALUES (46, 63);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (46, NULL, 4, 'INIT', 63, 63, '初始入库', 'INIT:46');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (47, 'S47', 8, '购物袋', 12.90, 1, '/images/products/home/shopping-bag-01.webp', '大号 可折叠', '个');
INSERT IGNORE INTO inventory (product_id, available) VALUES (47, 77);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (47, NULL, 4, 'INIT', 77, 77, '初始入库', 'INIT:47');
INSERT IGNORE INTO product (id, sku, category_id, name, price, active, image_path, spec, unit) VALUES (48, 'S48', 8, '衣物防尘罩', 19.90, 1, '/images/products/home/garment-bag-01.webp', '3只装 加厚', '组');
INSERT IGNORE INTO inventory (product_id, available) VALUES (48, 49);
INSERT IGNORE INTO stock_movement (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key) VALUES (48, NULL, 4, 'INIT', 49, 49, '初始入库', 'INIT:48');

-- V007 到店收款结算字段与约束
SET NAMES utf8mb4;
USE daily_shop;
ALTER TABLE shop_order
  ADD COLUMN settled_at DATETIME(3) NULL COMMENT '收款交付时间(UTC)',
  ADD COLUMN settled_by BIGINT NULL COMMENT '经办店员',
  ADD COLUMN settled_amount DECIMAL(12,2) NULL COMMENT '实收金额',
  ADD CONSTRAINT fk_order_settled_by FOREIGN KEY (settled_by) REFERENCES app_user (id) ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT ck_order_settled CHECK (
    (settled_at IS NULL AND settled_by IS NULL AND settled_amount IS NULL)
    OR (settled_at IS NOT NULL AND settled_by IS NOT NULL AND settled_amount IS NOT NULL
        AND status = 'COMPLETED' AND settled_amount = total_amount)
  );

-- V008 25 款在架商品与实拍图路径（保留 48 款数据，其余 23 款下架，不删除不重编号）
SET NAMES utf8mb4;
USE daily_shop;
UPDATE product SET active=1, image_path='/images/products25/S1.webp' WHERE id=1;
UPDATE product SET active=1, image_path='/images/products25/S2.webp' WHERE id=2;
UPDATE product SET active=1, image_path='/images/products25/S3.webp' WHERE id=3;
UPDATE product SET active=1, image_path='/images/products25/S4.webp' WHERE id=4;
UPDATE product SET active=1, image_path='/images/products25/S5.webp' WHERE id=5;
UPDATE product SET active=0 WHERE id=6;
UPDATE product SET active=0 WHERE id=7;
UPDATE product SET active=0 WHERE id=8;
UPDATE product SET active=1, image_path='/images/products25/S9.webp' WHERE id=9;
UPDATE product SET active=0 WHERE id=10;
UPDATE product SET active=1, image_path='/images/products25/S11.webp' WHERE id=11;
UPDATE product SET active=0 WHERE id=12;
UPDATE product SET active=0 WHERE id=13;
UPDATE product SET active=1, image_path='/images/products25/S14.webp' WHERE id=14;
UPDATE product SET active=1, image_path='/images/products25/S15.webp' WHERE id=15;
UPDATE product SET active=1, image_path='/images/products25/S16.webp' WHERE id=16;
UPDATE product SET active=0 WHERE id=17;
UPDATE product SET active=0 WHERE id=18;
UPDATE product SET active=1, image_path='/images/products25/S19.webp' WHERE id=19;
UPDATE product SET active=1, image_path='/images/products25/S20.webp' WHERE id=20;
UPDATE product SET active=0 WHERE id=21;
UPDATE product SET active=0 WHERE id=22;
UPDATE product SET active=0 WHERE id=23;
UPDATE product SET active=1, image_path='/images/products25/S24.webp' WHERE id=24;
UPDATE product SET active=1, image_path='/images/products25/S25.webp' WHERE id=25;
UPDATE product SET active=1, image_path='/images/products25/S26.webp' WHERE id=26;
UPDATE product SET active=0 WHERE id=27;
UPDATE product SET active=0 WHERE id=28;
UPDATE product SET active=1, image_path='/images/products25/S29.webp' WHERE id=29;
UPDATE product SET active=0 WHERE id=30;
UPDATE product SET active=1, image_path='/images/products25/S31.webp' WHERE id=31;
UPDATE product SET active=0 WHERE id=32;
UPDATE product SET active=1, image_path='/images/products25/S33.webp' WHERE id=33;
UPDATE product SET active=0 WHERE id=34;
UPDATE product SET active=0 WHERE id=35;
UPDATE product SET active=1, image_path='/images/products25/S36.webp' WHERE id=36;
UPDATE product SET active=1, image_path='/images/products25/S37.webp' WHERE id=37;
UPDATE product SET active=0 WHERE id=38;
UPDATE product SET active=1, image_path='/images/products25/S39.webp' WHERE id=39;
UPDATE product SET active=1, image_path='/images/products25/S40.webp' WHERE id=40;
UPDATE product SET active=0 WHERE id=41;
UPDATE product SET active=0 WHERE id=42;
UPDATE product SET active=1, image_path='/images/products25/S43.webp' WHERE id=43;
UPDATE product SET active=1, image_path='/images/products25/S44.webp' WHERE id=44;
UPDATE product SET active=0 WHERE id=45;
UPDATE product SET active=0 WHERE id=46;
UPDATE product SET active=1, image_path='/images/products25/S47.webp' WHERE id=47;
UPDATE product SET active=0 WHERE id=48;

-- V009 本店百万历史订单生成批次、收藏关系与快照批次字段
SET NAMES utf8mb4;
USE daily_shop;

CREATE TABLE IF NOT EXISTS seed_batch (
  id BIGINT NOT NULL AUTO_INCREMENT,
  batch_code VARCHAR(64) NOT NULL,
  seed BIGINT NOT NULL,
  rule_version VARCHAR(32) NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'RUNNING',
  expected_orders BIGINT NOT NULL DEFAULT 0,
  actual_orders BIGINT NOT NULL DEFAULT 0,
  cursor_day DATE NULL,
  meta JSON NULL,
  started_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  finished_at DATETIME(3) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_seed_batch_code (batch_code),
  CONSTRAINT ck_seed_batch_status CHECK (status IN ('RUNNING','SUCCESS','FAILED'))
) ENGINE=InnoDB COMMENT='本店模拟数据生成批次与断点';

ALTER TABLE shop_order
  ADD COLUMN seed_batch_id BIGINT NULL COMMENT '模拟生成批次，实时业务为空',
  ADD KEY idx_order_seed_batch (seed_batch_id),
  ADD CONSTRAINT fk_order_seed_batch FOREIGN KEY (seed_batch_id) REFERENCES seed_batch (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE behavior_event
  ADD COLUMN seed_batch_id BIGINT NULL COMMENT '模拟生成批次，实时业务为空',
  ADD KEY idx_behavior_seed_batch (seed_batch_id),
  ADD CONSTRAINT fk_behavior_seed_batch FOREIGN KEY (seed_batch_id) REFERENCES seed_batch (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT;

CREATE TABLE IF NOT EXISTS product_favorite (
  id BIGINT NOT NULL AUTO_INCREMENT,
  buyer_id BIGINT NOT NULL,
  product_id BIGINT NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_favorite_buyer_product (buyer_id, product_id),
  KEY idx_favorite_product (product_id),
  CONSTRAINT fk_favorite_buyer FOREIGN KEY (buyer_id) REFERENCES app_user (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT,
  CONSTRAINT fk_favorite_product FOREIGN KEY (product_id) REFERENCES product (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB COMMENT='本店商品收藏关系';
