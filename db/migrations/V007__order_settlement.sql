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
