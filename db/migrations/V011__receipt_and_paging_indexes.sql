-- V011 历史实收/缺凭证检查与主表稳定分页索引（仅新增索引，不改业务数据）
SET NAMES utf8mb4;
USE daily_shop;

ALTER TABLE shop_order
  ADD INDEX idx_order_settled_status (status, settled_at, id),
  ADD INDEX idx_order_created_id (created_at, id);

ALTER TABLE order_status_history
  ADD INDEX idx_history_to_created_order (to_status, created_at, order_id);
