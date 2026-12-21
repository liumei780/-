package com.daily.shop.auth;

import com.daily.shop.common.ApiException;

public final class UserContext {
    private static final ThreadLocal<UserPrincipal> CURRENT = new ThreadLocal<>();

    private UserContext() {
    }

    public static void set(UserPrincipal user) {
        CURRENT.set(user);
    }

    public static UserPrincipal get() {
        UserPrincipal user = CURRENT.get();
        if (user == null) {
            throw ApiException.unauthorized("未登录或登录已过期");
        }
        return user;
    }

    public static UserPrincipal getOrNull() {
        return CURRENT.get();
    }

    public static long id() {
        return get().id();
    }

    public static void clear() {
        CURRENT.remove();
    }
}
