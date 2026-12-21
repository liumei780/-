-- 重置交易演示状态，保留 TIANCHI 历史基线与导入批次。
USE daily_shop;
START TRANSACTION;

DELETE FROM cart_add_request;
DELETE FROM stock_movement WHERE kind <> 'INIT';
DELETE FROM order_status_history;
DELETE FROM order_item;
DELETE FROM shop_order;
DELETE FROM cart_item;
DELETE FROM behavior_event WHERE source = 'LIVE';

UPDATE inventory
SET available = CASE product_id
  WHEN 1 THEN 1
  WHEN 2 THEN 10
  WHEN 3 THEN 0
  ELSE available
END WHERE product_id IN (1,2,3);
COMMIT;

-- 演示种子流水与重置后的余额保持一致（INIT:1=1, INIT:2=10）
SELECT p.id, p.sku, p.name, i.available
FROM product p JOIN inventory i ON i.product_id = p.id
ORDER BY p.id;
