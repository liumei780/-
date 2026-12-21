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

ALTER TABLE stock_movement
  ADD COLUMN seed_batch_id BIGINT NULL COMMENT '模拟生成批次，实时业务为空',
  ADD KEY idx_movement_seed_batch (seed_batch_id),
  ADD CONSTRAINT fk_movement_seed_batch FOREIGN KEY (seed_batch_id) REFERENCES seed_batch (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT;
