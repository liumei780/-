package com.daily.shop.catalog;

import com.daily.shop.auth.UserContext;
import com.daily.shop.common.ApiException;
import com.daily.shop.common.db.ReadOnly;
import com.daily.shop.common.TimeUtil;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.RoundingMode;
import java.time.LocalDateTime;
import java.util.List;
import java.util.regex.Pattern;

@Service
public class ProductService {
    private static final Pattern VIEW_ID = Pattern.compile("^[A-Za-z0-9_-]{8,64}$");
    private final ProductMapper productMapper;

    public ProductService(ProductMapper productMapper) {
        this.productMapper = productMapper;
    }

    public List<ProductDto> list(Long categoryId, String keyword, Boolean inStock, String sort) {
        String safeSort = switch (sort == null ? "" : sort) {
            case "price_asc", "price_desc" -> sort;
            default -> "default";
        };
        String kw = keyword == null || keyword.isBlank() ? null : keyword.trim();
        return productMapper.findActive(categoryId, kw, inStock, safeSort)
                .stream().map(ProductService::toDto).toList();
    }

    public ProductDto detail(long id) {
        ProductRow row = productMapper.findActiveById(id);
        if (row == null) {
            throw ApiException.notFound("商品不存在或已下架");
        }
        return toDto(row);
    }

    @ReadOnly
    public List<CategoryDto> categories() {
        return productMapper.findCategories().stream()
                .map(c -> new CategoryDto(String.valueOf(c.getId()), c.getCode(), c.getName()))
                .toList();
    }

    @Transactional
    public void recordView(long productId, String viewId) {
        if (viewId == null || !VIEW_ID.matcher(viewId).matches()) {
            throw ApiException.badRequest("INVALID_VIEW_ID", "viewId 必须为 8-64 位 UUID/URL 安全字符");
        }
        ProductRow product = productMapper.findActiveById(productId);
        if (product == null) {
            throw ApiException.notFound("商品不存在或已下架");
        }
        long buyerId = UserContext.id();
        LocalDateTime now = TimeUtil.nowUtc();
        String eventKey = "PV:" + buyerId + ":" + productId + ":" + viewId;
        productMapper.recordView(String.valueOf(buyerId), String.valueOf(productId),
                String.valueOf(product.getCategoryId()), now, eventKey);
    }

    private static ProductDto toDto(ProductRow row) {
        return new ProductDto(String.valueOf(row.getId()), row.getSku(), row.getName(),
                row.getPrice().setScale(2, RoundingMode.UNNECESSARY).toPlainString(),
                row.getAvailable(), Boolean.TRUE.equals(row.getActive()),
                new CategoryDto(String.valueOf(row.getCategoryId()), null, row.getCategoryName()),
                row.getImagePath() == null ? "" : row.getImagePath(),
                row.getSpec() == null ? "" : row.getSpec(),
                row.getUnit() == null ? "件" : row.getUnit());
    }

    public record ProductDto(String id, String sku, String name, String price, int available,
                             boolean active, CategoryDto category, String imageUrl, String spec, String unit) {
    }

    public record CategoryDto(String id, String code, String name) {
    }
}
