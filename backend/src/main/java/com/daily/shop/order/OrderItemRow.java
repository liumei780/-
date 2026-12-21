package com.daily.shop.order;

import java.math.BigDecimal;

public class OrderItemRow {
    private Long id;
    private Long orderId;
    private Long productId;
    private String skuSnapshot;
    private String nameSnapshot;
    private BigDecimal unitPrice;
    private Integer qty;
    private String specSnapshot;
    private String unitSnapshot;
    private String imagePathSnapshot;

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
    }

    public Long getOrderId() {
        return orderId;
    }

    public void setOrderId(Long orderId) {
        this.orderId = orderId;
    }

    public Long getProductId() {
        return productId;
    }

    public void setProductId(Long productId) {
        this.productId = productId;
    }

    public String getSkuSnapshot() {
        return skuSnapshot;
    }

    public void setSkuSnapshot(String skuSnapshot) {
        this.skuSnapshot = skuSnapshot;
    }

    public String getNameSnapshot() {
        return nameSnapshot;
    }

    public void setNameSnapshot(String nameSnapshot) {
        this.nameSnapshot = nameSnapshot;
    }

    public BigDecimal getUnitPrice() {
        return unitPrice;
    }

    public void setUnitPrice(BigDecimal unitPrice) {
        this.unitPrice = unitPrice;
    }

    public Integer getQty() {
        return qty;
    }

    public void setQty(Integer qty) { this.qty = qty; }
    public String getSpecSnapshot() { return specSnapshot; }
    public void setSpecSnapshot(String specSnapshot) { this.specSnapshot = specSnapshot; }
    public String getUnitSnapshot() { return unitSnapshot; }
    public void setUnitSnapshot(String unitSnapshot) { this.unitSnapshot = unitSnapshot; }
    public String getImagePathSnapshot() { return imagePathSnapshot; }
    public void setImagePathSnapshot(String imagePathSnapshot) { this.imagePathSnapshot = imagePathSnapshot; }
}
