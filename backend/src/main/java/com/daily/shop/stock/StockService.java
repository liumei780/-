package com.daily.shop.stock;

import com.daily.shop.common.ApiException;
import com.daily.shop.common.DeadlockRetry;
import com.daily.shop.common.TimeUtil;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;

import java.math.RoundingMode;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

@Service
public class StockService {
    private final StockMapper stockMapper;
    private final StockTxService stockTxService;

    public StockService(StockMapper stockMapper, StockTxService stockTxService) {
        this.stockMapper = stockMapper;
        this.stockTxService = stockTxService;
    }

    public List<InventoryDto> listInventory() {
        return stockMapper.listInventory().stream()
                .map(row -> new InventoryDto(String.valueOf(row.getProductId()), row.getSku(),
                        row.getName(), row.getCategoryName(),
                        row.getPrice().setScale(2, RoundingMode.HALF_UP).toPlainString(),
                        row.getAvailable(), Boolean.TRUE.equals(row.getActive()),
                        TimeUtil.formatUtc(row.getUpdatedAt()),
                        row.getImagePath() == null ? "" : row.getImagePath(),
                        row.getSpec() == null ? "" : row.getSpec(),
                        row.getUnit() == null ? "件" : row.getUnit()))
                .toList();
    }

    public RestockResult restock(long clerkId, long productId, int qty, String reason, String requestKey) {
        if (qty <= 0 || qty > 1_000_000) {
            throw ApiException.badRequest("INVALID_QTY", "补货数量必须为正整数");
        }
        if (reason == null || reason.isBlank() || reason.length() > 255) {
            throw ApiException.badRequest("INVALID_REASON", "补货原因必填且不超过 255 字符");
        }
        if (requestKey == null || requestKey.isBlank() || requestKey.length() > 64) {
            throw ApiException.badRequest("INVALID_REQUEST_KEY", "requestKey 必填且不超过 64 字符");
        }
        return DeadlockRetry.run(3, () -> {
            try {
                return stockTxService.restock(clerkId, productId, qty, reason.trim(), requestKey);
            } catch (DuplicateKeyException e) {
                // 请求号被其他商品占用（或并发重放），事务已整体回滚
                throw ApiException.conflict("IDEMPOTENCY_CONFLICT", "requestKey 已用于其他补货请求");
            }
        });
    }

    public List<MovementDto> movements(long productId, int limit) {
        int safeLimit = Math.max(1, Math.min(limit, 200));
        return stockMapper.listMovements(productId, safeLimit).stream()
                .map(m -> new MovementDto(String.valueOf(m.getId()), String.valueOf(m.getProductId()),
                        m.getOrderId() == null ? null : String.valueOf(m.getOrderId()),
                        String.valueOf(m.getActorId()), m.getActorName(), m.getKind(), m.getDelta(),
                        m.getBalanceAfter(), m.getReason(), m.getOpKey(),
                        TimeUtil.formatUtc(m.getCreatedAt())))
                .toList();
    }

    public record InventoryDto(String productId, String sku, String name, String categoryName,
                               String price, int available, boolean active, String updatedAt,
                               String imageUrl, String spec, String unit) {
    }

    public record RestockResult(String productId, int available, String movementId, String opKey) {
    }

    public record MovementDto(String id, String productId, String orderId, String actorId,
                              String actorName, String kind, int delta, int balanceAfter,
                              String reason, String opKey, String createdAt) {
    }
}
