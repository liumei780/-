package com.daily.shop.common.db;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * 标记只读查询，优先路由到从库。若从库不可用或复制延迟超阈值，自动回落主库。
 * 注意：不要与 @Transactional 同时使用；事务内读写必须走主库。
 */
@Target(ElementType.METHOD)
@Retention(RetentionPolicy.RUNTIME)
public @interface ReadOnly {
}
