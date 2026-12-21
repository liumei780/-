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
