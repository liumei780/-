package com.daily.shop.auth;

import com.daily.shop.common.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/v1/auth")
public class AuthController {
    private final AuthService authService;

    public AuthController(AuthService authService) {
        this.authService = authService;
    }

    @PostMapping("/login")
    @Operation(summary = "登录", description = "返回 JWT、角色与过期时间")
    public ApiResponse<AuthService.LoginResult> login(@Valid @RequestBody LoginRequest request) {
        return ApiResponse.ok(authService.login(request.loginName(), request.password()));
    }

    @GetMapping("/me")
    @Operation(summary = "当前登录账号")
    public ApiResponse<Map<String, Object>> me() {
        UserPrincipal user = UserContext.get();
        return ApiResponse.ok(Map.of(
                "userId", String.valueOf(user.id()),
                "loginName", user.loginName(),
                "role", user.role()));
    }

    public record LoginRequest(
            @NotBlank(message = "不能为空") @Size(max = 64) String loginName,
            @NotBlank(message = "不能为空") @Size(max = 128) String password) {
    }
}
