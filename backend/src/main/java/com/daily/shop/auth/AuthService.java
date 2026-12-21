package com.daily.shop.auth;

import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

@Service
public class AuthService {
    private final UserMapper userMapper;
    private final PasswordEncoder passwordEncoder;
    private final JwtService jwtService;

    public AuthService(UserMapper userMapper, PasswordEncoder passwordEncoder, JwtService jwtService) {
        this.userMapper = userMapper;
        this.passwordEncoder = passwordEncoder;
        this.jwtService = jwtService;
    }

    public LoginResult login(String loginName, String password) {
        UserAccount account = userMapper.findByLoginName(loginName);
        if (account == null || !passwordEncoder.matches(password, account.getPasswordHash())) {
            throw ApiException.unauthorized("账号或口令错误");
        }
        if (!account.isEnabled()) {
            throw ApiException.forbidden("账号已停用");
        }
        UserPrincipal principal = new UserPrincipal(account.getId(), account.getLoginName(), account.getRoleCode());
        JwtService.IssuedToken issued = jwtService.issue(principal);
        return new LoginResult(issued.token(), account.getRoleCode(),
                TimeUtil.formatUtc(issued.expiresAt()), account.getLoginName(),
                String.valueOf(account.getId()));
    }

    public record LoginResult(String token, String role, String expiresAt,
                              String loginName, String userId) {
    }
}
