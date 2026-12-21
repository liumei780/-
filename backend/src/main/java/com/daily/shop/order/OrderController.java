package com.daily.shop.order;

import com.daily.shop.auth.RequireRole;
import com.daily.shop.auth.UserContext;
import com.daily.shop.auth.UserPrincipal;
import com.daily.shop.common.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/v1/orders")
@RequireRole("BUYER")
public class OrderController {
    private final OrderService orderService;

    public OrderController(OrderService orderService) {
        this.orderService = orderService;
    }

    @PostMapping
    @Operation(summary = "结算选中购物车行", description = "服务端重查价格、上下架与可用量；requestKey 幂等")
    public ApiResponse<OrderService.CheckoutResult> checkout(
            @Valid @RequestBody OrderService.CheckoutRequest request) {
        return ApiResponse.ok(orderService.checkout(UserContext.id(), request));
    }

    @GetMapping
    @Operation(summary = "我的订单列表")
    public ApiResponse<Map<String, Object>> list(
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int limit) {
        return ApiResponse.ok(orderService.listBuyerPage(UserContext.id(), page, limit));
    }

    @GetMapping("/{id}")
    @Operation(summary = "我的订单详情")
    public ApiResponse<OrderService.OrderDetail> detail(@PathVariable long id) {
        return ApiResponse.ok(orderService.detailForBuyer(UserContext.id(), id));
    }

    @PostMapping("/{id}/cancel")
    @Operation(summary = "取消订单", description = "仅 PENDING 可取消，回补库存并写唯一流水")
    public ApiResponse<Map<String, String>> cancel(@PathVariable long id) {
        UserPrincipal user = UserContext.get();
        String status = orderService.cancel(user, id);
        return ApiResponse.ok(Map.of("id", String.valueOf(id), "status", status));
    }
}
