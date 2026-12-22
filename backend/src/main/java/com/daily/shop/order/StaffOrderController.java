package com.daily.shop.order;

import com.daily.shop.auth.RequireRole;
import com.daily.shop.auth.UserContext;
import com.daily.shop.common.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/v1/staff/orders")
@RequireRole("CLERK")
public class StaffOrderController {
    private final OrderService orderService;

    public StaffOrderController(OrderService orderService) {
        this.orderService = orderService;
    }

    @GetMapping
    @Operation(summary = "店员订单工作台", description = "按状态与创建时间筛选")
    public ApiResponse<Map<String, Object>> list(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String from,
            @RequestParam(required = false) String to,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false) String cursor,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int limit) {
        return ApiResponse.ok(orderService.listStaffPage(status, from, to, keyword, cursor, page, limit));
    }

    @GetMapping("/summary")
    @Operation(summary = "订单管理汇总")
    public ApiResponse<Map<String, Object>> summary() {
        return ApiResponse.ok(orderService.staffSummary());
    }

    @GetMapping("/records")
    @Operation(summary = "订单状态明细页")
    public ApiResponse<Map<String, Object>> records(@RequestParam String scope,
            @RequestParam(required = false) String day,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false) String cursor,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int limit) {
        return ApiResponse.ok(orderService.staffRecords(scope, day, keyword, page, limit));
    }

    @GetMapping("/receipts")
    @Operation(summary = "今日实收逐笔明细")
    public ApiResponse<Map<String, Object>> receipts(
            @RequestParam(required = false) String day,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false) String cursor,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int limit) {
        return ApiResponse.ok(orderService.staffReceipts(day, keyword, page, limit));
    }

    @GetMapping("/{id}")
    @Operation(summary = "订单详情（含商品快照与状态历史）")
    public ApiResponse<OrderService.OrderDetail> detail(@PathVariable long id) {
        return ApiResponse.ok(orderService.detailForStaff(id));
    }

    @PostMapping("/{id}/complete")
    @Operation(summary = "确认完结订单", description = "仅 PENDING 可流转到 COMPLETED")
    public ApiResponse<Map<String, String>> complete(@PathVariable long id,
            @org.springframework.web.bind.annotation.RequestBody(required = false) SettleRequest request) {
        java.math.BigDecimal amount = request == null ? null : request.receivedAmount();
        String status = orderService.complete(UserContext.id(), id, amount);
        return ApiResponse.ok(Map.of("id", String.valueOf(id), "status", status));
    }

    public record SettleRequest(java.math.BigDecimal receivedAmount) {
    }
}
