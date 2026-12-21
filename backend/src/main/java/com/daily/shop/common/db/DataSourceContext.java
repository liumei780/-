package com.daily.shop.common.db;

import java.util.function.Supplier;

public final class DataSourceContext {
    private static final ThreadLocal<Db> CURRENT = new ThreadLocal<>();
    private static final ThreadLocal<Db> ACTUAL = new ThreadLocal<>();

    private DataSourceContext() {
    }

    public static void set(Db db) {
        CURRENT.set(db);
    }

    public static Db get() {
        return CURRENT.get();
    }

    public static void clear() {
        CURRENT.remove();
        ACTUAL.remove();
    }

    public static void clearActual() {
        ACTUAL.remove();
    }

    public static void recordActual(Db db) {
        ACTUAL.set(db);
    }

    public static Db getActual() {
        return ACTUAL.get();
    }

    public static <T> T callPrimary(Supplier<T> supplier) {
        Db previous = CURRENT.get();
        CURRENT.set(Db.PRIMARY);
        try {
            return supplier.get();
        } finally {
            restore(previous);
        }
    }

    public static void restore(Db previous) {
        if (previous == null) {
            CURRENT.remove();
        } else {
            CURRENT.set(previous);
        }
    }
}
