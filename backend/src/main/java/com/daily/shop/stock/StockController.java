package com.daily.shop.stock;

import com.daily.shop.auth.RequireRole;
import com.daily.shop.auth.UserContext;
import com.daily.shop.common.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/v1/staff")
@RequireRole("CLERK")
public class StockController {
    private final StockService stockService;

    public StockController(StockService stockService) {
        this.stockService = stockService;
    }

    @GetMapping("/inventory")
    @Operation(summary = "库存列表")
    public ApiResponse<List<StockService.InventoryDto>> inventory() {
        return ApiResponse.ok(stockService.listInventory());
    }

    @PostMapping("/restocks")
    @Operation(summary = "补货", description = "请求号幂等；立即生成带操作人、差额与余额的流水")
    public ApiResponse<StockService.RestockResult> restock(@Valid @RequestBody RestockRequest request) {
        return ApiResponse.ok(stockService.restock(UserContext.id(), request.productId(),
                request.qty(), request.reason(), request.requestKey()));
    }

    @GetMapping("/inventory/{productId}/movements")
    @Operation(summary = "库存流水")
    public ApiResponse<List<StockService.MovementDto>> movements(
            @PathVariable long productId,
            @RequestParam(defaultValue = "50") int limit) {
        return ApiResponse.ok(stockService.movements(productId, limit));
    }

    public record RestockRequest(@NotNull @Min(1) Long productId,
                                 @NotNull @Min(1) Integer qty,
                                 @NotBlank String reason,
                                 @NotBlank String requestKey) {
    }
}
