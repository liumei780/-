package com.daily.shop;

import com.daily.shop.common.db.ReplicaHealth;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

import java.lang.reflect.Field;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class ReplicaHealthPolicyTest {

    private static ReplicaHealth health(boolean enabled) {
        return new ReplicaHealth(new DriverManagerDataSource("jdbc:mysql://127.0.0.1:1/none"),
                5, 30_000, enabled);
    }

    private static void set(Object target, String name, Object value) throws Exception {
        Field f = ReplicaHealth.class.getDeclaredField(name);
        f.setAccessible(true);
        f.set(target, value);
    }

    @Test
    void strictReplicaUsabilityPolicy() throws Exception {
        ReplicaHealth h = health(true);
        set(h, "configured", true);
        set(h, "available", true);
        set(h, "lagSeconds", 0L);
        set(h, "lastCheckedMillis", System.currentTimeMillis());
        assertTrue(h.isReplicaUsable());

        set(h, "lagSeconds", 5L);
        assertTrue(h.isReplicaUsable(), "lag == threshold is allowed");

        set(h, "lagSeconds", 6L);
        assertFalse(h.isReplicaUsable());

        set(h, "lagSeconds", -1L);
        assertFalse(h.isReplicaUsable(), "unknown lag must not route to replica");

        set(h, "lagSeconds", 0L);
        set(h, "available", false);
        assertFalse(h.isReplicaUsable());

        set(h, "available", true);
        set(h, "lastCheckedMillis", System.currentTimeMillis() - 31_000);
        assertFalse(h.isReplicaUsable(), "stale health result must not route to replica");

        ReplicaHealth disabled = health(false);
        set(disabled, "configured", true);
        set(disabled, "available", true);
        set(disabled, "lagSeconds", 0L);
        set(disabled, "lastCheckedMillis", System.currentTimeMillis());
        assertFalse(disabled.isReplicaUsable(), "single-db mode disables replica routing");
    }
}
