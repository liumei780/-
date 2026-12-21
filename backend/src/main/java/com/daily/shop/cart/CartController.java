package com.daily.shop.cart;

import com.daily.shop.auth.RequireRole;
import com.daily.shop.auth.UserContext;
import com.daily.shop.common.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/cart")
@RequireRole("BUYER")
public class CartController {
    private final CartService cartService;

    public CartController(CartService cartService) {
        this.cartService = cartService;
    }

    @GetMapping
    @Operation(summary = "查看购物车")
    public ApiResponse<CartService.CartView> cart() {
        return ApiResponse.ok(cartService.getCart(UserContext.id()));
    }

    @PostMapping("/items")
    @Operation(summary = "加入购物车", description = "同一 requestKey 重放不会重复增加数量或 cart 事件")
    public ApiResponse<CartService.CartView> add(@Valid @RequestBody AddRequest request) {
        return ApiResponse.ok(cartService.addItem(UserContext.id(), request.productId(),
                request.qty(), request.requestKey()));
    }

    @PatchMapping("/items/{id}")
    @Operation(summary = "修改购物车数量", description = "使用 version 做乐观锁")
    public ApiResponse<CartService.CartView> update(@PathVariable long id,
                                                    @Valid @RequestBody UpdateRequest request) {
        return ApiResponse.ok(cartService.updateQty(UserContext.id(), id, request.qty(), request.version()));
    }

    @DeleteMapping("/items/{id}")
    @Operation(summary = "移除购物车行")
    public ApiResponse<CartService.CartView> remove(@PathVariable long id) {
        return ApiResponse.ok(cartService.removeItem(UserContext.id(), id));
    }

    public record AddRequest(@NotNull @Min(1) Long productId,
                             @NotNull @Min(1) Integer qty,
                             @NotBlank String requestKey) {
    }

    public record UpdateRequest(@NotNull @Min(1) Integer qty,
                                @NotNull @Min(0) Integer version) {
    }
}
