package com.daily.shop.analytics;

import java.time.LocalDateTime;

public class EventBoundary {
    private LocalDateTime minAt;
    private LocalDateTime maxAt;

    public LocalDateTime getMinAt() {
        return minAt;
    }

    public void setMinAt(LocalDateTime minAt) {
        this.minAt = minAt;
    }

    public LocalDateTime getMaxAt() {
        return maxAt;
    }

    public void setMaxAt(LocalDateTime maxAt) {
        this.maxAt = maxAt;
    }
}
