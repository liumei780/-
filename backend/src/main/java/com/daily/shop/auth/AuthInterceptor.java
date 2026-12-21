package com.daily.shop.auth;

import com.daily.shop.common.ApiException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.core.annotation.AnnotatedElementUtils;
import org.springframework.stereotype.Component;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.servlet.HandlerInterceptor;

import java.util.Arrays;

@Component
public class AuthInterceptor implements HandlerInterceptor {
    private static final String BEARER = "Bearer ";
    private final JwtService jwtService;

    public AuthInterceptor(JwtService jwtService) {
        this.jwtService = jwtService;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        if ("OPTIONS".equalsIgnoreCase(request.getMethod()) || !(handler instanceof HandlerMethod method)) {
            return true;
        }
        String header = request.getHeader("Authorization");
        if (header == null || !header.startsWith(BEARER)) {
            throw ApiException.unauthorized("缺少登录凭证");
        }
        UserPrincipal user = jwtService.parse(header.substring(BEARER.length()).trim());
        RequireRole require = AnnotatedElementUtils.findMergedAnnotation(method.getMethod(), RequireRole.class);
        if (require == null) {
            require = AnnotatedElementUtils.findMergedAnnotation(method.getBeanType(), RequireRole.class);
        }
        if (require != null && Arrays.stream(require.value()).noneMatch(user::is)) {
            throw ApiException.forbidden("当前角色无权访问该资源");
        }
        // 角色校验通过后再写入线程上下文；403 不会留下身份残留
        UserContext.set(user);
        return true;
    }

    @Override
    public void afterCompletion(HttpServletRequest request, HttpServletResponse response,
                                Object handler, Exception ex) {
        UserContext.clear();
    }
}
