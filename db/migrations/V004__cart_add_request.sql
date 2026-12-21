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
