package com.daily.shop.analytics;

import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.dao.DataAccessException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 热门商品图文榜：仅通过主库只读 analytics_ro 查询已授权的行为/商品列。 */
@Service
public class OpsCatalogAnalyticsService {
    private final JdbcTemplate analyticsPrimary;

    public OpsCatalogAnalyticsService(@Qualifier("analyticsPrimaryJdbcTemplate") JdbcTemplate analyticsPrimary) {
        this.analyticsPrimary = analyticsPrimary;
    }

    public Map<String, Object> topProducts(String source, String from, String to, String eventType, Integer topK) {
        LocalDateTime fromUtc = TimeUtil.parseUtc(from);
        LocalDateTime toUtc = TimeUtil.parseUtc(to);
        if (fromUtc == null && toUtc == null) {
            LocalDate today = LocalDate.now(TimeUtil.BEIJING);
            toUtc = TimeUtil.beijingDayStartUtc(today.plusDays(1));
            fromUtc = TimeUtil.beijingDayStartUtc(today.minusDays(29));
        }
        if (fromUtc == null || toUtc == null || !fromUtc.isBefore(toUtc)) {
            throw ApiException.badRequest("INVALID_RANGE", "时间范围必须左闭右开");
        }
        if (eventType != null && !eventType.isBlank()
                && !List.of("pv", "fav", "cart", "buy").contains(eventType)) {
            throw ApiException.badRequest("INVALID_TYPE", "eventType 仅支持 pv/fav/cart/buy");
        }
        int k = topK == null ? 10 : Math.max(1, Math.min(topK, 20));
        StringBuilder sql = new StringBuilder(
                "SELECT p.id, p.name, p.spec, p.unit, p.image_path AS imageUrl, c.name AS categoryName, "
                        + "COUNT(*) AS eventCount, SUM(e.event_type='buy') AS buyCount "
                        + "FROM behavior_event e JOIN product p ON p.id = CAST(e.item_key AS UNSIGNED) "
                        + "JOIN category c ON c.id = p.category_id "
                        + "WHERE e.source='LIVE' AND e.event_at >= ? AND e.event_at < ? ");
        List<Object> params = new ArrayList<>(List.of(fromUtc, toUtc));
        if (eventType != null && !eventType.isBlank()) {
            sql.append("AND e.event_type = ? ");
            params.add(eventType);
        }
        sql.append("GROUP BY p.id, p.name, p.spec, p.unit, p.image_path, c.name "
                + "ORDER BY eventCount DESC, p.id ASC LIMIT ?");
        params.add(k);
        List<Map<String, Object>> rows = new ArrayList<>();
        try {
            for (Map<String, Object> r : analyticsPrimary.queryForList(sql.toString(), params.toArray())) {
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("id", r.get("id"));
                row.put("name", r.get("name"));
                row.put("spec", r.get("spec"));
                row.put("unit", r.get("unit"));
                row.put("imageUrl", r.get("imageUrl"));
                row.put("categoryName", r.get("categoryName"));
                row.put("count", ((Number) r.get("eventCount")).longValue());
                row.put("buyCount", r.get("buyCount") == null ? 0L : ((Number) r.get("buyCount")).longValue());
                rows.add(row);
            }
        } catch (DataAccessException ex) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "ANALYTICS_UNAVAILABLE", "统计库暂不可用");
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("source", "LIVE");
        out.put("from", TimeUtil.formatUtc(fromUtc));
        out.put("to", TimeUtil.formatUtc(toUtc));
        out.put("eventType", eventType == null || eventType.isBlank() ? null : eventType);
        out.put("rows", rows);
        return out;
    }
}
