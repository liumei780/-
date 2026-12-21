package com.daily.shop.common;

import com.fasterxml.jackson.annotation.JsonInclude;

@JsonInclude(JsonInclude.Include.ALWAYS)
public record ApiResponse<T>(String code, String message, T data, String requestId) {

    public static <T> ApiResponse<T> ok(T data) {
        return new ApiResponse<>("OK", "OK", data, RequestContext.requestId());
    }

    public static <T> ApiResponse<T> ok(String message, T data) {
        return new ApiResponse<>("OK", message, data, RequestContext.requestId());
    }

    public static ApiResponse<Object> error(String code, String message) {
        return new ApiResponse<>(code, message, null, RequestContext.requestId());
    }

    public static ApiResponse<Object> error(String code, String message, Object data) {
        return new ApiResponse<>(code, message, data, RequestContext.requestId());
    }
}
