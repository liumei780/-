package com.daily.shop.stock;

import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

@Service
public class StockTxService {
    private final StockMapper stockMapper;

    public StockTxService(StockMapper stockMapper) {
        this.stockMapper = stockMapper;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED, rollbackFor = Exception.class)
    public StockService.RestockResult restock(long clerkId, long productId, int qty,
                                              String reason, String requestKey) {
        String opKey = "RESTOCK:" + requestKey;
        var inv = stockMapper.lockInventory(productId);
        if (inv == null) {
            throw ApiException.notFound("商品或库存记录不存在");
        }
        // 锁住库存行后再做当前读；同一请求号的并发请求在此串行化
        MovementRow existing = stockMapper.findMovementByOpKey(opKey);
        if (existing != null) {
            if (!existing.getProductId().equals(productId) || !existing.getDelta().equals(qty)) {
                throw ApiException.conflict("IDEMPOTENCY_CONFLICT", "requestKey 已用于其他补货请求");
            }
            return new StockService.RestockResult(String.valueOf(productId), inv.getAvailable(),
                    String.valueOf(existing.getId()), opKey);
        }
        int balance = inv.getAvailable() + qty;
        int changed = stockMapper.addInventory(productId, qty);
        if (changed != 1) {
            throw new IllegalStateException("库存更新失败 productId=" + productId);
        }
        stockMapper.insertMovement(productId, clerkId, "RESTOCK", qty, balance,
                reason, opKey, TimeUtil.nowUtc());
        MovementRow created = stockMapper.findMovementByOpKey(opKey);
        return new StockService.RestockResult(String.valueOf(productId), balance,
                created == null ? null : String.valueOf(created.getId()), opKey);
    }
}
