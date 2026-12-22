package com.daily.shop.analytics;

import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;
import com.daily.shop.common.db.ReadOnly;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 只读统计查询。使用 @ReadOnly 走从库；从库不可用或延迟超阈值时由路由自动回落主库。
 */
@Service
public class AnalyticsQueryService {
    private static final List<String> TYPES = List.of("pv", "fav", "cart", "buy");
    private final AnalyticsMapper analyticsMapper;

    public AnalyticsQueryService(AnalyticsMapper analyticsMapper) {
        this.analyticsMapper = analyticsMapper;
    }

    // 调用方先选择数据源。事务在同一物理连接上读取所有概览指标。
    @ReadOnly
    @org.springframework.transaction.annotation.Transactional(readOnly = true,
            isolation = org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    public Map<String, Object> overview(String source, LocalDateTime from, LocalDateTime to, int topK) {
        Map<String, Object> result = new LinkedHashMap<>();
        List<Map<String, Object>> sourceCounts = analyticsMapper.sourceCounts().stream()
                .map(c -> Map.<String, Object>of("source", c.getSource(), "count", c.getCount()))
                .toList();
        result.put("sourceCounts", sourceCounts);

        EventBoundary boundary = analyticsMapper.boundary(source);
        if (boundary == null) {
            boundary = new EventBoundary();
        }
        LocalDateTime fromUtc = from;
        LocalDateTime toUtc = to;
        if (fromUtc == null) {
            fromUtc = boundary.getMinAt() != null ? boundary.getMinAt()
                    : (toUtc != null ? toUtc.minusDays(7) : null);
        }
        if (toUtc == null && boundary.getMaxAt() != null) {
            toUtc = boundary.getMaxAt().plusNanos(1_000_000L);
        }
        if (fromUtc == null || toUtc == null) {
            result.put("range", Map.of());
            result.put("eventTypeCounts", zeroTypeCounts());
            result.put("daily", List.of());
            result.put("topCategories", List.of());
            return result;
        }
        if (!fromUtc.isBefore(toUtc)) {
            throw ApiException.badRequest("INVALID_RANGE", "时间范围必须左闭右开");
        }
        if (ChronoUnit.DAYS.between(TimeUtil.beijingDate(fromUtc), TimeUtil.beijingDate(toUtc)) > 4000) {
            throw ApiException.badRequest("RANGE_TOO_LARGE", "统计窗口不能超过 4000 天（约 10 年）");
        }

        List<DailyTypeCount> rows = analyticsMapper.dailyTypeCounts(source, fromUtc, toUtc);
        Map<LocalDate, long[]> byDate = new HashMap<>();
        long[] totals = new long[4];
        for (DailyTypeCount row : rows) {
            int idx = TYPES.indexOf(row.getEventType());
            if (idx < 0) {
                continue;
            }
            long[] values = byDate.computeIfAbsent(row.getStatDate(), d -> new long[4]);
            values[idx] += row.getCount();
            totals[idx] += row.getCount();
        }
        List<Map<String, Object>> daily = new ArrayList<>();
        LocalDate start = TimeUtil.beijingDate(fromUtc);
        LocalDate end = TimeUtil.beijingDate(toUtc.minusNanos(1_000_000L));
        for (LocalDate d = start; !d.isAfter(end); d = d.plusDays(1)) {
            long[] values = byDate.getOrDefault(d, new long[4]);
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("date", d.toString());
            for (int i = 0; i < TYPES.size(); i++) {
                item.put(TYPES.get(i), values[i]);
            }
            daily.add(item);
        }

        Map<String, Object> typeCounts = new LinkedHashMap<>();
        for (int i = 0; i < TYPES.size(); i++) {
            typeCounts.put(TYPES.get(i), totals[i]);
        }
        List<Map<String, Object>> categories = analyticsMapper.topCategories(source, fromUtc, toUtc, topK)
                .stream()
                .map(c -> Map.<String, Object>of("categoryKey", c.getCategoryKey(), "count", c.getCount()))
                .toList();
        result.put("range", Map.of("from", TimeUtil.formatUtc(fromUtc),
                "to", TimeUtil.formatUtc(toUtc)));
        result.put("eventTypeCounts", typeCounts);
        result.put("daily", daily);
        result.put("topCategories", categories);
        return result;
    }

    @ReadOnly
    public List<EventRow> events(String source, String subjectKey, String categoryKey,
                                 String eventType, String itemKey, Integer hour,
                                 LocalDateTime from, LocalDateTime to,
                                 LocalDateTime cursorTime, Long cursorId, int limit) {
        return analyticsMapper.findEvents(source, blankToNull(subjectKey), blankToNull(categoryKey),
                blankToNull(eventType), blankToNull(itemKey), hour, from, to, cursorTime, cursorId, limit);
    }

    @ReadOnly
    public long countEvents(String source, String subjectKey, String categoryKey,
                            String eventType, String itemKey, Integer hour,
                            LocalDateTime from, LocalDateTime to) {
        return analyticsMapper.countEvents(source, blankToNull(subjectKey), blankToNull(categoryKey),
                blankToNull(eventType), blankToNull(itemKey), hour, from, to);
    }

    @ReadOnly
    public List<HourCount> purchaseHours(String source, LocalDateTime from, LocalDateTime to) {
        return analyticsMapper.purchaseHours(source, from, to);
    }

    @ReadOnly
    public List<TypeCount> countByType(String source, LocalDateTime from, LocalDateTime to, String type) {
        return analyticsMapper.countByType(source, from, to, type);
    }

    @ReadOnly
    public List<DailyTypeCount> trendByDay(String source, LocalDateTime from, LocalDateTime to, String type) {
        return analyticsMapper.trendByDay(source, from, to, type);
    }

    @ReadOnly
    public List<CategoryCount> topCategories(String source, LocalDateTime from, LocalDateTime to, int topK) {
        return analyticsMapper.topCategories(source, from, to, topK);
    }

    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value;
    }

    private static Map<String, Object> zeroTypeCounts() {
        Map<String, Object> counts = new LinkedHashMap<>();
        for (String type : TYPES) {
            counts.put(type, 0L);
        }
        return counts;
    }
}
