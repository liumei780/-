package com.daily.shop.common;

import org.springframework.dao.PessimisticLockingFailureException;

import java.util.function.Supplier;

/** 死锁/锁等待失败时退出原事务，限次退避重试整个幂等请求。 */
public final class DeadlockRetry {
    private DeadlockRetry() {
    }

    public static <T> T run(int attempts, Supplier<T> action) {
        PessimisticLockingFailureException last = null;
        for (int i = 0; i < attempts; i++) {
            try {
                return action.get();
            } catch (PessimisticLockingFailureException e) {
                last = e;
                if (i == attempts - 1) {
                    break;
                }
                try {
                    Thread.sleep(50L * (i + 1) + (long) (Math.random() * 30));
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                    throw e;
                }
            }
        }
        throw last;
    }
}
