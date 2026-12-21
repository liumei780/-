package com.daily.shop.cart;

import com.daily.shop.catalog.ProductMapper;
import com.daily.shop.catalog.ProductRow;
import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDateTime;
import java.util.List;

@Service
public class CartService {
    private final CartMapper cartMapper;
    private final ProductMapper productMapper;

    public CartService(CartMapper cartMapper, ProductMapper productMapper) {
        this.cartMapper = cartMapper;
        this.productMapper = productMapper;
    }

    public CartView getCart(long buyerId) {
        Long cartId = cartMapper.findCartId(buyerId);
        if (cartId == null) {
            throw ApiException.notFound("购物车不存在");
        }
        return toView(cartId);
    }

    @Transactional
    public CartView addItem(long buyerId, long productId, int qty, String requestKey) {
        if (qty <= 0 || qty > 999) {
            throw ApiException.badRequest("INVALID_QTY", "数量必须在 1-999 之间");
        }
        if (requestKey == null || requestKey.isBlank() || requestKey.length() > 64) {
            throw ApiException.badRequest("INVALID_REQUEST_KEY", "requestKey 必填且不超过 64 字符");
        }
        long cartId = lockOrCreateCart(buyerId);
        String eventKey = "CART:" + buyerId + ":" + requestKey;
        // 新幂等记录：同键同载荷返回当前购物车；同键异商品或异数量返回 409
        CartAddRequestRow prior = cartMapper.findCartAddRequest(buyerId, requestKey);
        if (prior != null) {
            if (prior.getProductId() != productId || prior.getQty() != qty) {
                throw ApiException.conflict("IDEMPOTENCY_CONFLICT",
                        "requestKey 已用于其他加购载荷");
            }
            return toView(cartId);
        }
        // 兼容旧卷中只有 behavior_event 的加购请求（无法核对历史数量，仅核对商品）
        String existingItem = cartMapper.findEventItemKey(eventKey);
        if (existingItem != null) {
            if (!existingItem.equals(String.valueOf(productId))) {
                throw ApiException.conflict("IDEMPOTENCY_CONFLICT", "requestKey 已用于其他商品");
            }
            return toView(cartId);
        }
        ProductRow product = productMapper.findActiveById(productId);
        if (product == null) {
            throw ApiException.notFound("商品不存在或已下架");
        }
        CartItemRow current = cartMapper.findItemByProduct(cartId, productId);
        if (current != null && current.getQty() + qty > 999) {
            throw ApiException.conflict("CART_QTY_LIMIT", "合并后数量不能超过 999",
                    java.util.Map.of("productId", String.valueOf(productId),
                            "currentQty", current.getQty(), "addQty", qty, "maxQty", 999));
        }
        cartMapper.addOrMerge(cartId, productId, qty);
        LocalDateTime now = TimeUtil.nowUtc();
        cartMapper.insertCartEvent(String.valueOf(buyerId), String.valueOf(productId),
                String.valueOf(product.getCategoryId()), now, eventKey);
        cartMapper.insertCartAddRequest(buyerId, requestKey, productId, qty, now);
        return toView(cartId);
    }

    @Transactional
    public CartView updateQty(long buyerId, long itemId, int qty, int version) {
        if (qty <= 0 || qty > 999) {
            throw ApiException.badRequest("INVALID_QTY", "数量必须在 1-999 之间");
        }
        if (version < 0) {
            throw ApiException.badRequest("INVALID_VERSION", "version 必须非负");
        }
        Long cartId = cartMapper.findCartIdForUpdate(buyerId);
        if (cartId == null) {
            throw ApiException.notFound("购物车不存在");
        }
        int changed = cartMapper.updateQty(cartId, itemId, qty, version);
        if (changed == 0) {
            CartItemRow current = cartMapper.findItem(cartId, itemId);
            if (current == null) {
                throw ApiException.notFound("购物车行不存在");
            }
            throw ApiException.conflict("VERSION_CONFLICT", "购物车已被其他操作修改，请刷新",
                    java.util.Map.of("cartItemId", String.valueOf(itemId),
                            "currentVersion", current.getVersion(),
                            "currentQty", current.getQty()));
        }
        return toView(cartId);
    }

    @Transactional
    public CartView removeItem(long buyerId, long itemId) {
        Long cartId = cartMapper.findCartIdForUpdate(buyerId);
        if (cartId == null) {
            throw ApiException.notFound("购物车不存在");
        }
        cartMapper.deleteItem(cartId, itemId);
        return toView(cartId);
    }

    private long lockOrCreateCart(long buyerId) {
        Long cartId = cartMapper.findCartIdForUpdate(buyerId);
        if (cartId != null) {
            return cartId;
        }
        cartMapper.insertCart(buyerId);
        Long created = cartMapper.findCartIdForUpdate(buyerId);
        if (created == null) {
            throw new IllegalStateException("购物车创建失败");
        }
        return created;
    }

    private CartView toView(long cartId) {
        List<CartItemRow> rows = cartMapper.findItems(cartId);
        List<CartItemDto> items = rows.stream().map(CartService::toDto).toList();
        BigDecimal total = rows.stream()
                .map(r -> r.getPrice().multiply(BigDecimal.valueOf(r.getQty())))
                .reduce(BigDecimal.ZERO, BigDecimal::add)
                .setScale(2, RoundingMode.HALF_UP);
        int totalQty = rows.stream().mapToInt(CartItemRow::getQty).sum();
        return new CartView(String.valueOf(cartId), items, total.toPlainString(), totalQty);
    }

    private static CartItemDto toDto(CartItemRow row) {
        return new CartItemDto(String.valueOf(row.getId()), String.valueOf(row.getProductId()),
                row.getSku(), row.getName(),
                row.getPrice().setScale(2, RoundingMode.HALF_UP).toPlainString(),
                row.getQty(), row.getVersion(), row.getAvailable(),
                Boolean.TRUE.equals(row.getActive()), String.valueOf(row.getCategoryId()),
                row.getImagePath() == null ? "" : row.getImagePath(),
                row.getSpec() == null ? "" : row.getSpec(),
                row.getUnit() == null ? "件" : row.getUnit());
    }

    public record CartView(String id, List<CartItemDto> items, String totalAmount, int totalQty) {
    }

    public record CartItemDto(String id, String productId, String sku, String name, String price,
                              int qty, int version, int available, boolean active, String categoryId,
                              String imageUrl, String spec, String unit) {
    }
}
