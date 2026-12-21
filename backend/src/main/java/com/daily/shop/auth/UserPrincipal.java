package com.daily.shop.auth;

public record UserPrincipal(long id, String loginName, String role) {
    public boolean is(String expected) {
        return expected.equals(role);
    }
}
