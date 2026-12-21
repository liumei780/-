package com.daily.shop.common;

public final class RequestContext {
    private static final ThreadLocal<String> REQUEST_ID = new ThreadLocal<>();

    private RequestContext() {
    }

    public static void setRequestId(String requestId) {
        REQUEST_ID.set(requestId);
    }

    public static String requestId() {
        return REQUEST_ID.get();
    }

    public static String requestIdOr(String fallback) {
        String id = REQUEST_ID.get();
        return id == null ? fallback : id;
    }

    public static void clear() {
        REQUEST_ID.remove();
    }
}
