-- V010 旧业务迁移映射表 + 运营助手只读完成销量所需列授权（仅新增，不改既有业务数据）
SET NAMES utf8mb4;
USE daily_shop;

CREATE TABLE IF NOT EXISTS legacy_id_map (
  id BIGINT NOT NULL AUTO_INCREMENT,
  entity VARCHAR(32) NOT NULL,
  legacy_id BIGINT NOT NULL,
  new_id BIGINT NOT NULL,
  order_id BIGINT NULL,
  note VARCHAR(255) NULL,
  migrated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_legacy_entity_id (entity, legacy_id),
  KEY idx_legacy_new (entity, new_id),
  KEY idx_legacy_order (order_id)
) ENGINE=InnoDB COMMENT='旧业务迁入映射（保留原单与缺失收款事实）';

-- 授权已统一由 ops/mysql/init-grants.sh（initdb V999__grants.sh）按环境变量创建并授权。
