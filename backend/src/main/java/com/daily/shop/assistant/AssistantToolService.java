package com.daily.shop.assistant;

import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;
import com.daily.shop.common.db.ReplicaHealth;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.dao.DataAccessException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 三个只读统计工具。SQL 全部使用绑定参数；默认走 analytics_ro 只读连接，
 * 该账号仅有 behavior_event 统计列的 SELECT 权限。
 */
@Service
public class AssistantToolService {
    private static final Logger log = LoggerFactory.getLogger(AssistantToolService.class);
    private static final List<String> TYPES = List.of("pv", "fav", "cart", "buy");
    private static final Set<String> TOOLS =
            Set.of("countByType", "trendByDay", "topCategories", "completedSales", "topProducts", "purchasePeaks");

    @org.springframework.beans.factory.annotation.Value("${app.instance-id:daily-shop}")
    private String instanceId;
    private final JdbcTemplate analytics;
    private final JdbcTemplate analyticsPrimary;
    private final ReplicaHealth replicaHealth;

    public AssistantToolService(@Qualifier("analyticsJdbcTemplate") JdbcTemplate analytics,
                                @Qualifier("analyticsPrimaryJdbcTemplate") JdbcTemplate analyticsPrimary,
                                ReplicaHealth replicaHealth) {
        this.analytics = analytics;
        this.analyticsPrimary = analyticsPrimary;
        this.replicaHealth = replicaHealth;
    }

    public ToolExecution execute(String tool, Map<String, Object> args) {
        if (tool == null || !TOOLS.contains(tool)) {
            throw ApiException.badRequest("INVALID_TOOL", "不支持的数据统计工具");
        }
        String source = normalizeSource(stringArg(args, "source"));
        LocalDateTime from = parseRequiredTime(stringArg(args, "from"), "from");
        LocalDateTime to = parseRequiredTime(stringArg(args, "to"), "to");
        if (!from.isBefore(to)) {
            throw ApiException.badRequest("INVALID_RANGE", "时间范围必须左闭右开");
        }
        if (ChronoUnit.DAYS.between(TimeUtil.beijingDate(from), TimeUtil.beijingDate(to)) > 4000) {
            throw ApiException.badRequest("RANGE_TOO_LARGE", "统计窗口不能超过 4000 天（约 10 年）");
        }
        String type = stringArg(args, "type");
        String itemKey = stringArg(args, "itemKey");
        if (itemKey != null && !itemKey.isBlank()) {
            itemKey = itemKey.trim();
            if (!itemKey.chars().allMatch(Character::isDigit)) throw ApiException.badRequest("INVALID_ITEM_KEY", "itemKey 必须是商品编号（数字），请使用商品目录中的 id");
        } else { itemKey = null; }
        String categoryKey = stringArg(args, "categoryKey");
        if (categoryKey != null && !categoryKey.isBlank()) {
            categoryKey = categoryKey.trim();
            if (!categoryKey.chars().allMatch(Character::isDigit)) throw ApiException.badRequest("INVALID_CATEGORY_KEY", "categoryKey 必须是分类编号（数字）");
        } else { categoryKey = null; }
        String subjectKey = stringArg(args, "subjectKey");
        boolean distinctSubject = Boolean.TRUE.equals(args.get("distinctSubject"));
        String sortBy = stringArg(args, "sortBy");
        if (sortBy != null && !sortBy.isBlank() && !Set.of("salesAmount", "soldUnits").contains(sortBy)) {
            throw ApiException.badRequest("INVALID_SORT_BY", "sortBy 仅支持 salesAmount/soldUnits");
        }
        String sortDirection = stringArg(args, "sortDirection");
        if (sortDirection != null && !sortDirection.isBlank() && !Set.of("asc", "desc").contains(sortDirection)) {
            throw ApiException.badRequest("INVALID_SORT_DIRECTION", "sortDirection 仅支持 asc/desc");
        }
        String sortDir = "asc".equals(sortDirection) ? "ASC" : "DESC";
        Integer hour = null;
        if (args.get("hour") != null && !String.valueOf(args.get("hour")).isBlank()) {
            try { hour = Integer.parseInt(String.valueOf(args.get("hour"))); }
            catch (NumberFormatException e) { throw ApiException.badRequest("INVALID_HOUR", "hour 必须为 0-23 整数"); }
            if (hour < 0 || hour > 23) throw ApiException.badRequest("INVALID_HOUR", "hour 必须为 0-23 整数");
        }
        if (type != null && !TYPES.contains(type)) {
            throw ApiException.badRequest("INVALID_TYPE", "type 仅支持 pv/fav/cart/buy");
        }
        int topK = 10;
        Object topKArg = args.get("topK");
        if (topKArg != null) {
            try {
                topK = Integer.parseInt(String.valueOf(topKArg));
            } catch (NumberFormatException e) {
                throw ApiException.badRequest("INVALID_TOPK", "topK 必须为整数");
            }
            topK = Math.max(1, Math.min(topK, 20));
        }

        Map<String, Object> filters = new LinkedHashMap<>();
        filters.put("source", source);
        filters.put("from", TimeUtil.formatUtc(from));
        filters.put("to", TimeUtil.formatUtc(to));
        filters.put("type", type);
        if (itemKey != null) filters.put("itemKey", itemKey);
        if (categoryKey != null && !categoryKey.isBlank()) filters.put("categoryKey", categoryKey);
        if (subjectKey != null && !subjectKey.isBlank()) filters.put("subjectKey", subjectKey);
        if (hour != null) filters.put("hour", hour);
        if (distinctSubject) filters.put("distinctSubject", true);
        if (sortBy != null && !sortBy.isBlank()) filters.put("sortBy", sortBy);
        if (sortDirection != null && !sortDirection.isBlank()) filters.put("sortDirection", sortDirection);
        if ("topCategories".equals(tool) || "topProducts".equals(tool)) {
            filters.put("topK", topK);
        }

        String route = ("completedSales".equals(tool) || !replicaHealth.isReplicaUsable()) ? "DB_PRIMARY" : "DB_REPLICA";
        filters.put("dataReadPath", route);
        return switch (tool) {
            case "countByType" -> countByType(source, from, to, type, itemKey, distinctSubject, filters);
            case "trendByDay" -> trendByDay(source, from, to, type, itemKey, filters);
            case "topCategories" -> topCategories(source, from, to, type, itemKey, topK, sortDir, filters);
            case "topProducts" -> topProducts(source, from, to, type, itemKey, topK, sortDir, filters);
            case "completedSales" -> completedSales(from, to, itemKey, topK, Boolean.TRUE.equals(args.get("ranking")), sortBy == null ? "soldUnits" : sortBy, sortDir, filters);
            case "purchasePeaks" -> purchasePeaks(source, from, to, type, itemKey, filters);
            default -> throw ApiException.badRequest("INVALID_TOOL", "不支持的工具");
        };
    }

    private ToolExecution countByType(String source, LocalDateTime from, LocalDateTime to,
                                      String type, String itemKey, boolean distinctSubject, Map<String, Object> filters) {
        StringBuilder sql = new StringBuilder(
                "SELECT event_type, COUNT(" + (distinctSubject ? "DISTINCT subject_key" : "*") + ") AS cnt FROM behavior_event "
                        + "WHERE source = ? AND event_at >= ? AND event_at < ?");
        List<Object> params = new ArrayList<>(List.of(source, from, to));
        if (type != null) {
            sql.append(" AND event_type = ?");
            params.add(type);
        }
        if (itemKey != null) { sql.append(" AND item_key = ?"); params.add(itemKey); }
        appendBehaviorFilters(sql, params, filters);
        sql.append(" GROUP BY event_type ORDER BY event_type");
        List<Map<String, Object>> raw = query(sql.toString(), params.toArray());
        Map<String, Long> counts = new LinkedHashMap<>();
        for (String t : TYPES) {
            counts.put(t, 0L);
        }
        for (Map<String, Object> row : raw) {
            counts.put(String.valueOf(row.get("event_type")),
                    ((Number) row.get("cnt")).longValue());
        }
        List<Map<String, Object>> rows = new ArrayList<>();
        for (String t : (type == null ? TYPES : List.of(type))) {
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("eventType", t);
            row.put("count", counts.getOrDefault(t, 0L));
            rows.add(row);
        }
        return new ToolExecution("countByType", filters, rows, sql.toString(), params);
    }

    private ToolExecution trendByDay(String source, LocalDateTime from, LocalDateTime to,
                                     String type, String itemKey, Map<String, Object> filters) {
        StringBuilder sql = new StringBuilder(
                "SELECT DATE(DATE_ADD(event_at, INTERVAL 8 HOUR)) AS stat_date, "
                        + "event_type, COUNT(*) AS cnt FROM behavior_event "
                        + "WHERE source = ? AND event_at >= ? AND event_at < ?");
        List<Object> params = new ArrayList<>(List.of(source, from, to));
        if (type != null) {
            sql.append(" AND event_type = ?");
            params.add(type);
        }
        if (itemKey != null) { sql.append(" AND item_key = ?"); params.add(itemKey); }
        appendBehaviorFilters(sql, params, filters);
        sql.append(" GROUP BY stat_date, event_type ORDER BY stat_date, event_type");
        List<Map<String, Object>> raw = query(sql.toString(), params.toArray());
        Map<String, Map<String, Long>> byDate = new LinkedHashMap<>();
        for (Map<String, Object> row : raw) {
            String date = String.valueOf(row.get("stat_date"));
            String t = String.valueOf(row.get("event_type"));
            byDate.computeIfAbsent(date, d -> new LinkedHashMap<>())
                    .put(t, ((Number) row.get("cnt")).longValue());
        }
        List<String> types = type == null ? TYPES : List.of(type);
        List<Map<String, Object>> rows = new ArrayList<>();
        LocalDate start = TimeUtil.beijingDate(from);
        LocalDate end = TimeUtil.beijingDate(to.minusNanos(1_000_000L));
        for (LocalDate d = start; !d.isAfter(end); d = d.plusDays(1)) {
            String date = d.toString();
            Map<String, Long> day = byDate.getOrDefault(date, Map.of());
            for (String t : types) {
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("date", date);
                row.put("eventType", t);
                row.put("count", day.getOrDefault(t, 0L));
                rows.add(row);
            }
        }
        return new ToolExecution("trendByDay", filters, rows, sql.toString(), params);
    }

    private ToolExecution topCategories(String source, LocalDateTime from, LocalDateTime to,
                                        String type, String itemKey, int topK, String sortDir, Map<String, Object> filters) {
        StringBuilder sql = new StringBuilder(
                "SELECT category_key, (SELECT c.name FROM category c WHERE c.id = CAST(behavior_event.category_key AS UNSIGNED)) AS category_name, COUNT(*) AS cnt FROM behavior_event "
                + "WHERE source = ? AND event_at >= ? AND event_at < ? "
                + "AND category_key IS NOT NULL ");
        List<Object> params = new ArrayList<>(List.of(source, from, to));
        if (type != null) {
            sql.append("AND event_type = ? ");
            params.add(type);
        }
        if (itemKey != null) {
            sql.append("AND item_key = ? ");
            params.add(itemKey);
        }
        sql.append("GROUP BY category_key ORDER BY cnt " + sortDir + ", category_key ASC LIMIT ?");
        params.add(topK);
        List<Map<String, Object>> raw = query(sql.toString(), params.toArray());
        List<Map<String, Object>> rows = raw.stream().map(r -> {
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("categoryKey", String.valueOf(r.get("category_key")));
            row.put("categoryName", r.get("category_name") == null ? null : String.valueOf(r.get("category_name")));
            row.put("count", ((Number) r.get("cnt")).longValue());
            return row;
        }).toList();
        return new ToolExecution("topCategories", filters, rows, sql.toString(), params);
    }

    private ToolExecution topProducts(String source, LocalDateTime from, LocalDateTime to,
                                      String type, String itemKey, int topK, String sortDir, Map<String, Object> filters) {
        StringBuilder sql = new StringBuilder(
                "SELECT item_key, COUNT(*) AS cnt FROM behavior_event "
                        + "WHERE source = ? AND event_at >= ? AND event_at < ? AND item_key IS NOT NULL ");
        List<Object> params = new ArrayList<>(List.of(source, from, to));
        if (type != null) { sql.append("AND event_type = ? "); params.add(type); }
        if (itemKey != null) { sql.append("AND item_key = ? "); params.add(itemKey); }
        appendBehaviorFilters(sql, params, filters);
        sql.append("GROUP BY item_key ORDER BY cnt " + sortDir + ", item_key ASC LIMIT ?");
        params.add(topK);
        List<Map<String, Object>> raw = query(sql.toString(), params.toArray());
        List<Map<String, Object>> rows = new ArrayList<>();
        for (Map<String, Object> r : raw) {
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("itemKey", String.valueOf(r.get("item_key")));
            row.put("count", ((Number) r.get("cnt")).longValue());
            rows.add(row);
        }
        filters.put("topK", topK);
        return new ToolExecution("topProducts", filters, rows, sql.toString(), params);
    }

    private ToolExecution completedSales(LocalDateTime from, LocalDateTime to, String itemKey, int topK,
                                         boolean ranking, String sortBy, String sortDir, Map<String, Object> filters) {
        if (filters.get("subjectKey") != null) {
            throw ApiException.badRequest("UNSUPPORTED_FILTER", "完成销量暂不支持按顾客筛选，请先清除用户筛选");
        }
        StringBuilder sql = new StringBuilder(
                "SELECT i.product_id, COUNT(*) AS settled_lines, SUM(i.qty) AS sold_units, "
                        + "SUM(i.unit_price * i.qty) AS sales_amount "
                        + "FROM shop_order o JOIN order_item i ON i.order_id = o.id "
                        + (filters.get("categoryKey") != null ? "JOIN product p ON p.id = i.product_id " : "")
                        + "WHERE o.status = 'COMPLETED' AND o.settled_by IS NOT NULL "
                        + "AND o.settled_amount = o.total_amount AND o.settled_at IS NOT NULL "
                        + "AND o.settled_at >= ? AND o.settled_at < ? ");
        List<Object> params = new ArrayList<>(List.of(from, to));
        if (itemKey != null) { sql.append("AND i.product_id = ? "); params.add(Long.parseLong(itemKey)); }
        if (filters.get("categoryKey") != null) { sql.append("AND p.category_id = ? "); params.add(Long.parseLong(String.valueOf(filters.get("categoryKey")))); }
        if (filters.get("hour") != null) { sql.append("AND HOUR(DATE_ADD(o.settled_at, INTERVAL 8 HOUR)) = ? "); params.add(filters.get("hour")); }
        sql.append("GROUP BY i.product_id ORDER BY ")
                .append("salesAmount".equals(sortBy) ? "sales_amount " + sortDir + ", i.product_id ASC " : "sold_units " + sortDir + ", i.product_id ASC ");
        String behaviorSql = "SELECT item_key, COUNT(*) AS cnt FROM behavior_event WHERE source = 'LIVE' "
                + "AND event_type = 'buy' AND event_at >= ? AND event_at < ?"
                + (itemKey != null ? " AND item_key = ?" : "")
                + (filters.get("categoryKey") != null ? " AND category_key = ?" : "")
                + (filters.get("hour") != null ? " AND HOUR(DATE_ADD(event_at, INTERVAL 8 HOUR)) = ?" : "")
                + " GROUP BY item_key";
        List<Object> behaviorParams = new ArrayList<>(List.of(from, to));
        if (itemKey != null) behaviorParams.add(itemKey);
        if (filters.get("categoryKey") != null) behaviorParams.add(filters.get("categoryKey"));
        if (filters.get("hour") != null) behaviorParams.add(filters.get("hour"));
        Map<String, Long> buyEvents = new LinkedHashMap<>();
        try {
            for (Map<String, Object> b : query(behaviorSql, behaviorParams.toArray())) {
                buyEvents.put(String.valueOf(b.get("item_key")), ((Number) b.get("cnt")).longValue());
            }
        } catch (DataAccessException e) {
            log.warn("assistant buy-event side count unavailable: {}", e.getMessage());
        }
        if (ranking) {
            sql.append("LIMIT ?");
            params.add(topK);
            filters.put("topK", topK);
        }
        List<Map<String, Object>> raw;
        try {
            raw = analyticsPrimary.queryForList(sql.toString(), params.toArray());
        } catch (DataAccessException ex) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "ANALYTICS_UNAVAILABLE",
                    "统计库暂不可用，请使用常规统计页面");
        }
        List<Map<String, Object>> rows = new ArrayList<>();
        for (Map<String, Object> r : raw) {
            String pid = String.valueOf(r.get("product_id"));
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("productId", pid);
            row.put("settledLines", ((Number) r.get("settled_lines")).longValue());
            row.put("soldUnits", ((Number) r.get("sold_units")).longValue());
            row.put("salesAmount", r.get("sales_amount") == null ? 0 : ((Number) r.get("sales_amount")).doubleValue());
            row.put("buyEvents", buyEvents.getOrDefault(pid, 0L));
            rows.add(row);
        }
        if (ranking && rows.size() > topK) rows = new ArrayList<>(rows.subList(0, topK));
        filters.put("toolScope", ranking ? "completedSalesRanking" : "completedSales");
        return new ToolExecution("completedSales", filters, rows, sql + " ; " + behaviorSql, params);
    }

    private ToolExecution purchasePeaks(String source, LocalDateTime from, LocalDateTime to,
                                        String type, String itemKey, Map<String, Object> filters) {
        StringBuilder sql = new StringBuilder(
                "SELECT HOUR(DATE_ADD(event_at, INTERVAL 8 HOUR)) AS h, COUNT(*) AS cnt "
                        + "FROM behavior_event WHERE source = ? AND event_at >= ? AND event_at < ? ");
        List<Object> params = new ArrayList<>(List.of(source, from, to));
        if (type != null) { sql.append("AND event_type = ? "); params.add(type); }
        if (itemKey != null) { sql.append("AND item_key = ? "); params.add(itemKey); }
        appendBehaviorFilters(sql, params, filters);
        sql.append("GROUP BY h ORDER BY h");
        List<Map<String, Object>> raw = query(sql.toString(), params.toArray());
        Map<Integer, Long> byHour = new LinkedHashMap<>();
        for (int h = 0; h < 24; h++) byHour.put(h, 0L);
        for (Map<String, Object> r : raw) {
            byHour.put(((Number) r.get("h")).intValue(), ((Number) r.get("cnt")).longValue());
        }
        long total = 0; long peak = 0; int peakHour = 0;
        List<Map<String, Object>> rows = new ArrayList<>();
        for (Map.Entry<Integer, Long> e : byHour.entrySet()) {
            total += e.getValue();
            if (e.getValue() > peak) { peak = e.getValue(); peakHour = e.getKey(); }
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("hour", e.getKey());
            row.put("count", e.getValue());
            rows.add(row);
        }
        List<Integer> peakHours = new ArrayList<>();
        if (peak > 0) for (int h = 0; h < 24; h++) if (byHour.get(h) == peak) peakHours.add(h);
        filters.put("total", total);
        filters.put("peakHour", peakHour);
        filters.put("peakCount", peak);
        filters.put("peakHours", peakHours);
        return new ToolExecution("purchasePeaks", filters, rows, sql.toString(), params);
    }

    private static void appendBehaviorFilters(StringBuilder sql, List<Object> params, Map<String, Object> filters) {
        if (filters.get("categoryKey") != null) { sql.append(" AND category_key = ?"); params.add(filters.get("categoryKey")); }
        if (filters.get("subjectKey") != null) { sql.append(" AND subject_key = ?"); params.add(filters.get("subjectKey")); }
        if (filters.get("hour") != null) { sql.append(" AND HOUR(DATE_ADD(event_at, INTERVAL 8 HOUR)) = ?"); params.add(filters.get("hour")); }
    }

    private List<Map<String, Object>> query(String sql, Object[] params) {
        boolean useReplica = replicaHealth.isReplicaUsable();
        if (!useReplica) {
            // 复制暂停/延迟未知/超过阈值/健康结果过期：直接走主库 analytics_ro
            return primaryQuery(sql, params);
        }
        try {
            return runQuery(analytics, sql, params);
        } catch (DataAccessException e) {
            log.warn("analytics replica unavailable, fallback to primary analytics_ro: {}", e.getMessage());
            return primaryQuery(sql, params);
        }
    }

    private List<Map<String, Object>> runQuery(JdbcTemplate template, String sql, Object[] params) {
        if (!"daily-shop-lab".equals(instanceId)) return template.queryForList(sql, params);
        // 只在 lab 记录同一物理连接的身份，既不新开连接，也不把身份返回给前端或模型。
        return template.execute((org.springframework.jdbc.core.ConnectionCallback<List<Map<String, Object>>>) conn -> {
            var pinned = new JdbcTemplate(new org.springframework.jdbc.datasource.SingleConnectionDataSource(conn, true));
            var rows = pinned.queryForList(sql, params);
            var id = pinned.queryForMap("SELECT CURRENT_USER() AS account, @@server_uuid AS db_uuid");
            log.info("LAB_ANALYTICS request={} account={} server={}",
                    com.daily.shop.common.RequestContext.requestId(), id.get("account"), id.get("db_uuid"));
            return rows;
        });
    }

    private List<Map<String, Object>> primaryQuery(String sql, Object[] params) {
        try {
            return runQuery(analyticsPrimary, sql, params);
        } catch (DataAccessException ex) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE,
                    "ANALYTICS_UNAVAILABLE", "统计库暂不可用，请使用常规统计页面");
        }
    }

    private static String normalizeSource(String source) {
        if (source == null || source.isBlank()) {
            return "LIVE";
        }
        if (!source.equals("LIVE")) {
            throw ApiException.badRequest("INVALID_SOURCE", "当前仅支持本店数据");
        }
        return "LIVE";
    }

    private static String stringArg(Map<String, Object> args, String key) {
        Object value = args.get(key);
        return value == null ? null : String.valueOf(value);
    }

    private static LocalDateTime parseRequiredTime(String value, String field) {
        if (value == null || value.isBlank()) {
            throw ApiException.badRequest("MISSING_TIME", "工具参数缺少 " + field);
        }
        String trimmed = value.trim();
        if (trimmed.matches("^\\d{4}-\\d{2}-\\d{2}$")) {
            return TimeUtil.beijingDayStartUtc(LocalDate.parse(trimmed));
        }
        return TimeUtil.parseUtc(trimmed);
    }

    public record ToolExecution(String tool, Map<String, Object> filters,
                                List<Map<String, Object>> rows, String sql, List<Object> params) {
    }
}
