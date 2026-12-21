package com.daily.shop.order;

import com.daily.shop.auth.UserPrincipal;
import com.daily.shop.catalog.ProductRow;
import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

@Service
public class OrderTxService {
    private final OrderMapper orderMapper;

    public OrderTxService(OrderMapper orderMapper) {
        this.orderMapper = orderMapper;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED, rollbackFor = Exception.class)
    public OrderService.CheckoutResult checkout(long buyerId, String requestKey, String requestHash,
                                                List<OrderService.NormalizedItem> items) {
        // 先锁买家购物车，再查询 request_key；全程只查一次，避免 MyBatis 一级缓存在
        // 并发等待后仍返回锁前缓存的空对象（旧实现在锁前后调用同一语句）。
        Long cartId = orderMapper.lockCart(buyerId);
        if (cartId == null) {
            orderMapper.insertCart(buyerId);
            cartId = orderMapper.lockCart(buyerId);
            if (cartId == null) {
                throw new IllegalStateException("购物车创建失败");
            }
        }

        // 已持有购物车行锁：同一买家同键请求在此串行化，此处读到的是前一笔已提交订单
        OrderRow existing = orderMapper.findByRequestKey(buyerId, requestKey);
        if (existing != null) {
            return replayRow(existing, requestHash);
        }

        List<Long> cartItemIds = items.stream().map(OrderService.NormalizedItem::id).toList();
        List<CartItemLockRow> lockedItems = orderMapper.lockCartItems(cartId, cartItemIds);
        Map<Long, CartItemLockRow> itemById = new HashMap<>();
        for (CartItemLockRow row : lockedItems) {
            itemById.put(row.getId(), row);
        }
        if (itemById.size() != cartItemIds.size()) {
            throw ApiException.conflict("VERSION_CONFLICT", "购物车行已被移除，请刷新",
                    Map.of("missingCartItemIds", cartItemIds.stream()
                            .filter(id -> !itemById.containsKey(id)).map(String::valueOf).toList()));
        }
        for (OrderService.NormalizedItem item : items) {
            CartItemLockRow row = itemById.get(item.id());
            if (!Objects.equals(row.getVersion(), item.version())) {
                throw ApiException.conflict("VERSION_CONFLICT", "购物车数量已变化，请刷新",
                        Map.of("cartItemId", String.valueOf(item.id()),
                                "expectedVersion", item.version(),
                                "currentVersion", row.getVersion()));
            }
        }

        List<Long> productIds = lockedItems.stream()
                .map(CartItemLockRow::getProductId)
                .distinct()
                .sorted()
                .toList();
        List<ProductRow> products = orderMapper.lockProducts(productIds);
        Map<Long, ProductRow> productById = new HashMap<>();
        for (ProductRow product : products) {
            productById.put(product.getId(), product);
        }
        for (Long productId : productIds) {
            ProductRow product = productById.get(productId);
            if (product == null || !Boolean.TRUE.equals(product.getActive())) {
                throw ApiException.conflict("PRODUCT_INACTIVE", "商品已下架，请刷新购物车",
                        Map.of("productId", String.valueOf(productId)));
            }
        }

        List<InventoryRow> inventories = orderMapper.lockInventories(productIds);
        Map<Long, Integer> availableByProduct = new HashMap<>();
        for (InventoryRow inv : inventories) {
            availableByProduct.put(inv.getProductId(), inv.getAvailable());
        }

        // 按商品聚合并检查可用量，任何一行不足则整笔不下扣减
        Map<Long, Integer> qtyByProduct = new LinkedHashMap<>();
        for (CartItemLockRow row : lockedItems) {
            qtyByProduct.merge(row.getProductId(), row.getQty(), Integer::sum);
        }
        List<Map<String, Object>> shortages = new ArrayList<>();
        for (Map.Entry<Long, Integer> entry : qtyByProduct.entrySet()) {
            int available = availableByProduct.getOrDefault(entry.getKey(), -1);
            if (available < entry.getValue()) {
                ProductRow product = productById.get(entry.getKey());
                Map<String, Object> detail = new LinkedHashMap<>();
                detail.put("productId", String.valueOf(entry.getKey()));
                detail.put("sku", product == null ? null : product.getSku());
                detail.put("name", product == null ? null : product.getName());
                detail.put("requested", entry.getValue());
                detail.put("available", Math.max(available, 0));
                shortages.add(detail);
            }
        }
        if (!shortages.isEmpty()) {
            throw ApiException.conflict("STOCK_SHORTAGE", "部分商品库存不足", Map.of("shortages", shortages));
        }

        BigDecimal total = BigDecimal.ZERO;
        for (CartItemLockRow row : lockedItems) {
            ProductRow product = productById.get(row.getProductId());
            total = total.add(product.getPrice().multiply(BigDecimal.valueOf(row.getQty())));
        }
        total = total.setScale(2, RoundingMode.HALF_UP);

        LocalDateTime now = TimeUtil.nowUtc();
        OrderRow order = new OrderRow();
        order.setBuyerId(buyerId);
        order.setRequestKey(requestKey);
        order.setRequestHash(requestHash);
        order.setStatus("PENDING");
        order.setTotalAmount(total);
        order.setCreatedAt(now);
        orderMapper.insertOrder(order);
        long orderId = order.getId();

        for (CartItemLockRow row : lockedItems) {
            ProductRow product = productById.get(row.getProductId());
            OrderItemRow item = new OrderItemRow();
            item.setOrderId(orderId);
            item.setProductId(product.getId());
            item.setSkuSnapshot(product.getSku());
            item.setNameSnapshot(product.getName());
            item.setUnitPrice(product.getPrice());
            item.setQty(row.getQty());
            item.setSpecSnapshot(product.getSpec());
            item.setUnitSnapshot(product.getUnit());
            item.setImagePathSnapshot(product.getImagePath());
            orderMapper.insertOrderItem(item);
        }

        orderMapper.insertStatusHistory(orderId, null, "PENDING", buyerId, now);

        // 固定按商品 ID 升序扣减，降低死锁概率。
        // 上面的 available<qty 预检只负责“整笔不进入扣减”；真正的多行回滚由外层
        // @Transactional 保证。故障注入验证见 scripts/verify_rollback.py：S1/S2 都已
        // UPDATE 扣减后，stock_movement 触发器抛错，库存恢复 1/10，订单/行/流水/buy 全归零。
        for (Long productId : productIds) {
            int qty = qtyByProduct.get(productId);
            int before = availableByProduct.getOrDefault(productId, 0);
            int changed = orderMapper.deductInventory(productId, qty);
            if (changed != 1) {
                throw ApiException.conflict("STOCK_SHORTAGE", "库存已被其他订单占用",
                        Map.of("productId", String.valueOf(productId)));
            }
            orderMapper.insertMovement(productId, orderId, buyerId, "ORDER_DEDUCT",
                    -qty, before - qty, "订单扣减", "DEDUCT:" + orderId + ":" + productId, now);
        }

        for (Long productId : productIds) {
            ProductRow product = productById.get(productId);
            orderMapper.insertBuyEvent(String.valueOf(buyerId), String.valueOf(productId),
                    String.valueOf(product.getCategoryId()), now,
                    "BUY:" + buyerId + ":" + requestKey + ":" + productId);
        }

        orderMapper.deleteCartItems(cartId, cartItemIds);
        return new OrderService.CheckoutResult(String.valueOf(orderId), "PENDING", total.toPlainString());
    }

    @Transactional(readOnly = true)
    public OrderService.CheckoutResult replay(long buyerId, String requestKey, String requestHash) {
        OrderRow order = orderMapper.findByRequestKey(buyerId, requestKey);
        if (order == null) {
            throw ApiException.conflict("IDEMPOTENCY_CONFLICT", "并发提交冲突，请稍后重试");
        }
        return replayRow(order, requestHash);
    }

    private static OrderService.CheckoutResult replayRow(OrderRow order, String requestHash) {
        if (!order.getRequestHash().equals(requestHash)) {
            throw ApiException.conflict("IDEMPOTENCY_CONFLICT",
                    "相同 requestKey 的请求载荷不一致");
        }
        return new OrderService.CheckoutResult(String.valueOf(order.getId()), order.getStatus(),
                order.getTotalAmount().setScale(2, RoundingMode.HALF_UP).toPlainString());
    }

    @Transactional(isolation = Isolation.READ_COMMITTED, rollbackFor = Exception.class)
    public String cancel(UserPrincipal actor, long orderId) {
        OrderRow order = orderMapper.lockOrder(orderId);
        if (order == null) {
            throw ApiException.notFound("订单不存在");
        }
        boolean allowed = order.getBuyerId() == actor.id() || "CLERK".equals(actor.role());
        if (!allowed) {
            throw ApiException.forbidden("只能取消自己的订单");
        }
        if ("CANCELLED".equals(order.getStatus())) {
            return "CANCELLED";
        }
        if ("COMPLETED".equals(order.getStatus())) {
            throw ApiException.conflict("STATUS_CONFLICT", "订单已完结，不能取消");
        }

        List<OrderItemRow> items = orderMapper.findItems(orderId);
        List<Long> productIds = items.stream().map(OrderItemRow::getProductId)
                .distinct().sorted().toList();
        Map<Long, Integer> availableByProduct = new HashMap<>();
        for (InventoryRow inv : orderMapper.lockInventories(productIds)) {
            availableByProduct.put(inv.getProductId(), inv.getAvailable());
        }
        LocalDateTime now = TimeUtil.nowUtc();
        for (OrderItemRow item : items) {
            int before = availableByProduct.getOrDefault(item.getProductId(), 0);
            int balance = before + item.getQty();
            int changed = orderMapper.addInventory(item.getProductId(), item.getQty());
            if (changed != 1) {
                throw new IllegalStateException("库存回补失败 productId=" + item.getProductId());
            }
            orderMapper.insertMovement(item.getProductId(), orderId, actor.id(), "CANCEL_RETURN",
                    item.getQty(), balance, "取消订单回补",
                    "CANCEL:" + orderId + ":" + item.getProductId(), now);
            availableByProduct.put(item.getProductId(), balance);
        }

        int changed = orderMapper.updateOrderStatus(orderId, "PENDING", "CANCELLED");
        if (changed != 1) {
            throw ApiException.conflict("STATUS_CONFLICT", "订单状态已变化，请刷新");
        }
        orderMapper.insertStatusHistory(orderId, "PENDING", "CANCELLED", actor.id(), now);
        return "CANCELLED";
    }

    @Transactional(isolation = Isolation.READ_COMMITTED, rollbackFor = Exception.class)
    public String complete(long clerkId, long orderId, BigDecimal receivedAmount) {
        OrderRow order = orderMapper.lockOrder(orderId);
        if (order == null) {
            throw ApiException.notFound("订单不存在");
        }
        if ("COMPLETED".equals(order.getStatus())) {
            return "COMPLETED";
        }
        if ("CANCELLED".equals(order.getStatus())) {
            throw ApiException.conflict("STATUS_CONFLICT", "订单已取消，不能结算");
        }
        BigDecimal amount = receivedAmount == null ? order.getTotalAmount() : receivedAmount;
        if (amount == null || amount.setScale(2, RoundingMode.HALF_UP)
                .compareTo(order.getTotalAmount().setScale(2, RoundingMode.HALF_UP)) != 0) {
            throw ApiException.badRequest("AMOUNT_MISMATCH", "实收金额与应收金额不一致");
        }
        LocalDateTime now = TimeUtil.nowUtc();
        int changed = orderMapper.updateOrderStatus(orderId, "PENDING", "COMPLETED");
        if (changed != 1) {
            throw ApiException.conflict("STATUS_CONFLICT", "订单状态已变化，请刷新");
        }
        orderMapper.settleOrder(orderId, clerkId, amount.setScale(2, RoundingMode.HALF_UP), now);
        orderMapper.insertStatusHistory(orderId, "PENDING", "COMPLETED", clerkId, now);
        return "COMPLETED";
    }
}
