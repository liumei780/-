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
  (product_id, order_id, actor_id, kind, delta, balance_after, reason, op_key, created_at)
VALUES
  (1, NULL, 4, 'INIT', 1,  1,  '演示种子初始入库', 'INIT:1', '2017-01-01 00:00:00'),
  (2, NULL, 4, 'INIT', 10, 10, '演示种子初始入库', 'INIT:2', '2017-01-01 00:00:00');

INSERT INTO cart (id, buyer_id) VALUES
  (1, 1),
  (2, 2);
