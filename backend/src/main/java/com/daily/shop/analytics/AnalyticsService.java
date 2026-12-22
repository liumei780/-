package com.daily.shop.analytics;

import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;
import com.daily.shop.common.db.DataSourceContext;
import com.daily.shop.common.db.Db;
import com.daily.shop.common.db.ReplicaHealth;
import org.springframework.dao.DataAccessException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Service
public class AnalyticsService {
    private static final Logger log = LoggerFactory.getLogger(AnalyticsService.class);
    private static final List<String> TYPES = List.of("pv", "fav", "cart", "buy");

    private final AnalyticsQueryService queryService;
    private final ReplicaHealth replicaHealth;
    private final StringRedisTemplate redis;
    private final ObjectMapper objectMapper;
    private final long cacheTtlSeconds;
    private volatile boolean lastReplicaUsable = false;
    private volatile long lastTransitionEpoch = -1L;
    private volatile long localGeneration = 0L;
    private volatile boolean generationSyncPending = false;
    private static final String GEN_KEY = "ops:overview:gen";

    public AnalyticsService(AnalyticsQueryService queryService, ReplicaHealth replicaHealth,
                            StringRedisTemplate redis, ObjectMapper objectMapper,
                            @Value("${app.analytics.cache-ttl-seconds:60}") long cacheTtlSeconds) {
        this.queryService = queryService;
        this.replicaHealth = replicaHealth;
        this.redis = redis;
        this.objectMapper = objectMapper;
        this.cacheTtlSeconds = cacheTtlSeconds;
    }

    public Map<String, Object> overview(String source, String from, String to, Integer topK) {
        String src = normalizeSource(source);
        int k = topK == null ? 10 : Math.max(1, Math.min(topK, 20));
        LocalDateTime fromUtc = TimeUtil.parseUtc(from);
        LocalDateTime toUtc = TimeUtil.parseUtc(to);
        if (fromUtc == null && toUtc == null) {
            LocalDate today = LocalDate.now(TimeUtil.BEIJING);
            toUtc = TimeUtil.beijingDayStartUtc(today.plusDays(1));
            fromUtc = TimeUtil.beijingDayStartUtc(today.minusDays(29));
        }
        boolean replicaUsable = replicaHealth.isReplicaUsable();
        handleReplicaTransition(replicaUsable);
        syncTransitionEpoch();
        // 按实际计算后的半开 UTC 范围构键，避免空参默认近 30 天命中 "null:null" 旧键
        String cacheKey = "ops:overview:v3:" + currentGeneration() + ":"
                + src + ":" + TimeUtil.formatUtc(fromUtc) + ":" + TimeUtil.formatUtc(toUtc) + ":" + k;
        String now = TimeUtil.formatUtc(TimeUtil.nowUtc());

        if (replicaUsable) {
            Map<String, Object> cached = readCache(cacheKey);
            if (cached != null) {
                cached.put("cached", true);
                cached.put("readPath", "REDIS");
                cached.put("servedAt", now);
                cached.put("replica", replicaInfoWithUsage(false));
                return cached;
            }
        }

        Map<String, Object> data;
        Db actual = null;
        DataSourceContext.clearActual();
        Db previousDb = DataSourceContext.get();
        DataSourceContext.set(replicaUsable ? Db.REPLICA : Db.PRIMARY);
        final LocalDateTime ovFrom = fromUtc;
        final LocalDateTime ovTo = toUtc;
        try {
            data = queryService.overview(src, ovFrom, ovTo, k);
            actual = DataSourceContext.getActual();
        } catch (DataAccessException | org.springframework.transaction.CannotCreateTransactionException e) {
            Db failedRoute = DataSourceContext.getActual();
            if (failedRoute != Db.REPLICA || !isConnectionFailure(e)) {
                DataSourceContext.clearActual();
                throw e;
            }
            log.warn("overview replica query failed, retry primary once: {}", e.getMessage());
            replicaUsable = false;
            DataSourceContext.clearActual();
            data = DataSourceContext.callPrimary(() -> queryService.overview(src, ovFrom, ovTo, k));
            actual = DataSourceContext.getActual();
        } finally {
            DataSourceContext.restore(previousDb);
            DataSourceContext.clearActual();
        }
        Db effective = actual != null ? actual : (replicaUsable ? Db.REPLICA : Db.PRIMARY);
        boolean usedReplica = effective == Db.REPLICA;
        data.put("asOf", now);
        data.put("originDb", usedReplica ? "REPLICA" : "PRIMARY");
        data.put("readPath", usedReplica ? "DB_REPLICA" : "DB_PRIMARY");
        data.put("servedAt", now);
        data.put("cached", false);
        data.put("replica", replicaInfoWithUsage(usedReplica));
        if (usedReplica) {
            writeCache(cacheKey, data);
        }
        return data;
    }

    public Map<String, Object> events(String source, String subjectKey, String categoryKey,
                                      String from, String to, String cursor, Integer limit) {
        return events(source, subjectKey, categoryKey, null, null, null, from, to, cursor, limit);
    }

    public Map<String, Object> events(String source, String subjectKey, String categoryKey,
                                      String eventType, String itemKey, Integer hour,
                                      String from, String to, String cursor, Integer limit) {
        String src = normalizeSource(source);
        int safeLimit = limit == null ? 20 : Math.max(1, Math.min(limit, 100));
        LocalDateTime fromUtc = TimeUtil.parseUtc(from);
        LocalDateTime toUtc = TimeUtil.parseUtc(to);
        if (fromUtc != null && toUtc != null && !fromUtc.isBefore(toUtc)) {
            throw ApiException.badRequest("INVALID_RANGE", "时间范围必须左闭右开");
        }
        if (eventType != null && !List.of("pv", "fav", "cart", "buy").contains(eventType)) {
            throw ApiException.badRequest("INVALID_TYPE", "行为类型仅支持 pv/fav/cart/buy");
        }
        if (hour != null && (hour < 0 || hour > 23)) {
            throw ApiException.badRequest("INVALID_HOUR", "小时必须在 0-23 之间");
        }
        if (hour != null && fromUtc != null && toUtc != null
                && TimeUtil.beijingDate(fromUtc).equals(TimeUtil.beijingDate(toUtc.minusNanos(1_000_000L)))) {
            fromUtc = fromUtc.plusHours(hour);
            toUtc = fromUtc.plusHours(1);
            hour = null;
        }
        boolean replicaUsable = replicaHealth.isReplicaUsable();
        handleReplicaTransition(replicaUsable);
        syncTransitionEpoch();
        Cursor decoded = decodeCursor(cursor);
        List<EventRow> rows;
        long totalCount = 0;
        Db actualEv = null;
        DataSourceContext.clearActual();
        Db previousDbEv = DataSourceContext.get();
        DataSourceContext.set(replicaUsable ? Db.REPLICA : Db.PRIMARY);
        final String fEventType = eventType;
        final String fItemKey = itemKey;
        final Integer fHour = hour;
        final LocalDateTime fFrom = fromUtc;
        final LocalDateTime fTo = toUtc;
        try {
            rows = queryService.events(src, subjectKey, categoryKey, fEventType, fItemKey, fHour, fFrom, fTo,
                    decoded == null ? null : decoded.time(), decoded == null ? null : decoded.id(),
                    safeLimit + 1);
            totalCount = queryService.countEvents(src, subjectKey, categoryKey, fEventType, fItemKey, fHour, fFrom, fTo);
            actualEv = DataSourceContext.getActual();
        } catch (DataAccessException | org.springframework.transaction.CannotCreateTransactionException e) {
            Db failedRoute = DataSourceContext.getActual();
            if (failedRoute != Db.REPLICA || !isConnectionFailure(e)) {
                DataSourceContext.clearActual();
                throw e;
            }
            log.warn("events replica query failed, retry primary once: {}", e.getMessage());
            replicaUsable = false;
            DataSourceContext.clearActual();
            final Cursor c2 = decoded;
            rows = DataSourceContext.callPrimary(() -> queryService.events(src, subjectKey, categoryKey,
                    fEventType, fItemKey, fHour, fFrom, fTo, c2 == null ? null : c2.time(), c2 == null ? null : c2.id(), safeLimit + 1));
            totalCount = DataSourceContext.callPrimary(() -> queryService.countEvents(src, subjectKey, categoryKey,
                    fEventType, fItemKey, fHour, fFrom, fTo));
            actualEv = DataSourceContext.getActual();
        } finally {
            DataSourceContext.restore(previousDbEv);
            DataSourceContext.clearActual();
        }
        Db effectiveEv = actualEv != null ? actualEv : (replicaUsable ? Db.REPLICA : Db.PRIMARY);
        replicaUsable = effectiveEv == Db.REPLICA;
        boolean hasMore = rows.size() > safeLimit;
        if (hasMore) {
            rows = new ArrayList<>(rows.subList(0, safeLimit));
        }
        List<Map<String, Object>> items = rows.stream().map(AnalyticsService::eventMap).toList();
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("items", items);
        result.put("totalCount", totalCount);
        result.put("nextCursor", hasMore && !rows.isEmpty() ? encodeCursor(rows.get(rows.size() - 1)) : null);
        String now = TimeUtil.formatUtc(TimeUtil.nowUtc());
        result.put("asOf", now);
        result.put("servedAt", now);
        result.put("originDb", replicaUsable ? "REPLICA" : "PRIMARY");
        result.put("readPath", replicaUsable ? "DB_REPLICA" : "DB_PRIMARY");
        result.put("cached", false);
        result.put("replica", replicaInfoWithUsage(replicaUsable));
        return result;
    }

    private static boolean isConnectionFailure(Throwable e) {
        for (Throwable cause = e; cause != null; cause = cause.getCause()) {
            if (cause instanceof org.springframework.dao.DataAccessResourceFailureException
                    || cause instanceof java.sql.SQLTransientConnectionException
                    || cause instanceof java.sql.SQLRecoverableException
                    || (cause instanceof java.sql.SQLException sql && sql.getSQLState() != null
                        && sql.getSQLState().startsWith("08"))) return true;
        }
        return false;
    }


    public Map<String, Object> purchasePeaks(String source, String start, String end) {
        String src = normalizeSource(source);
        LocalDate s = parseDate(start, "start");
        LocalDate e = parseDate(end, "end");
        if (e.isBefore(s)) throw ApiException.badRequest("INVALID_RANGE", "结束日期不能早于开始日期");
        if (ChronoUnit.DAYS.between(s, e) > 4000) throw ApiException.badRequest("RANGE_TOO_LARGE", "统计范围不能超过 4000 天（约 10 年）");
        LocalDateTime from = TimeUtil.beijingDayStartUtc(s);
        LocalDateTime to = TimeUtil.beijingDayStartUtc(e.plusDays(1));
        List<HourCount> raw = queryService.purchaseHours(src, from, to);
        long[] counts = new long[24];
        for (HourCount h : raw) if (h.getHour() != null && h.getHour() >= 0 && h.getHour() < 24) counts[h.getHour()] = h.getCount();
        long total = 0; long max = 0;
        for (long c : counts) { total += c; if (c > max) max = c; }
        List<Integer> peakHours = new ArrayList<>();
        if (max > 0) for (int i = 0; i < 24; i++) if (counts[i] == max) peakHours.add(i);
        List<Map<String, Object>> buckets = new ArrayList<>();
        for (int i = 0; i < 24; i++) buckets.add(Map.of("hour", i, "count", counts[i]));
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("source", src);
        out.put("start", s.toString());
        out.put("end", e.toString());
        out.put("asOf", TimeUtil.formatUtc(TimeUtil.nowUtc()));
        out.put("total", total);
        out.put("peakHours", peakHours);
        out.put("buckets", buckets);
        return out;
    }

    private static LocalDate parseDate(String value, String field) {
        if (value == null || value.isBlank()) throw ApiException.badRequest("MISSING_DATE", "缺少日期参数 " + field);
        try { return LocalDate.parse(value.trim()); }
        catch (Exception ex) { throw ApiException.badRequest("INVALID_DATE", "日期格式应为 YYYY-MM-DD"); }
    }

    private void handleReplicaTransition(boolean usable) {
        if (usable && !lastReplicaUsable) {
            bumpGeneration();
        }
        lastReplicaUsable = usable;
    }

    private void syncTransitionEpoch() {
        long epoch = replicaHealth.getTransitionEpoch();
        if (epoch != lastTransitionEpoch) {
            if (lastTransitionEpoch >= 0) {
                bumpGeneration();
            }
            lastTransitionEpoch = epoch;
        }
    }

    private void bumpGeneration() {
        try {
            redis.opsForValue().increment(GEN_KEY);
            generationSyncPending = false;
        } catch (Exception e) {
            localGeneration++;
            generationSyncPending = true;
            log.debug("redis generation bump failed, bypass old cache until sync: {}", e.getMessage());
        }
    }

    private String currentGeneration() {
        if (generationSyncPending) {
            // Redis 曾不可达：在确认成功递增新代次前，始终绕过旧缓存，避免恢复后命中旧键
            try {
                Long next = redis.opsForValue().increment(GEN_KEY);
                generationSyncPending = false;
                return String.valueOf(next);
            } catch (Exception e) {
                return "L" + localGeneration;
            }
        }
        try {
            String gen = redis.opsForValue().get(GEN_KEY);
            if (gen != null) {
                return gen;
            }
        } catch (Exception e) {
            // fall back to local generation
        }
        return "L" + localGeneration;
    }

    private Map<String, Object> replicaInfoWithUsage(boolean usedReplica) {
        Map<String, Object> info = new LinkedHashMap<>();
        info.put("enabled", replicaHealth.isEnabled());
        info.put("configured", replicaHealth.isConfigured());
        info.put("available", replicaHealth.isAvailable());
        info.put("usable", replicaHealth.isReplicaUsable());
        info.put("lagSeconds", replicaHealth.getLagSeconds());
        info.put("lastError", replicaHealth.getLastError());
        info.put("usedReplica", usedReplica);
        info.put("checkedAt", replicaHealth.getCheckedAt());
        return info;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> readCache(String key) {
        try {
            String json = redis.opsForValue().get(key);
            if (json == null) {
                return null;
            }
            return objectMapper.readValue(json, new TypeReference<LinkedHashMap<String, Object>>() {
            });
        } catch (Exception e) {
            log.debug("redis read failed: {}", e.getMessage());
            return null;
        }
    }

    private void writeCache(String key, Map<String, Object> data) {
        try {
            redis.opsForValue().set(key, objectMapper.writeValueAsString(data),
                    Duration.ofSeconds(cacheTtlSeconds));
        } catch (Exception e) {
            log.debug("redis write failed: {}", e.getMessage());
        }
    }

    private static Map<String, Object> eventMap(EventRow row) {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("id", String.valueOf(row.getId()));
        map.put("source", row.getSource());
        map.put("subjectKey", row.getSubjectKey());
        map.put("itemKey", row.getItemKey());
        map.put("categoryKey", row.getCategoryKey());
        map.put("eventType", row.getEventType());
        map.put("eventAt", TimeUtil.formatUtc(row.getEventAt()));
        map.put("batchId", row.getBatchId() == null ? null : String.valueOf(row.getBatchId()));
        map.put("eventKey", row.getEventKey());
        return map;
    }

    private static String encodeCursor(EventRow row) {
        String raw = TimeUtil.epochMilli(row.getEventAt()) + "|" + row.getId();
        return Base64.getUrlEncoder().withoutPadding()
                .encodeToString(raw.getBytes(StandardCharsets.UTF_8));
    }

    private static Cursor decodeCursor(String cursor) {
        if (cursor == null || cursor.isBlank()) {
            return null;
        }
        try {
            String raw = new String(Base64.getUrlDecoder().decode(cursor), StandardCharsets.UTF_8);
            String[] parts = raw.split("\\|");
            if (parts.length != 2) {
                throw new IllegalArgumentException("bad cursor");
            }
            return new Cursor(TimeUtil.fromEpochMilli(Long.parseLong(parts[0])),
                    Long.parseLong(parts[1]));
        } catch (IllegalArgumentException e) {
            throw ApiException.badRequest("INVALID_CURSOR", "cursor 无效");
        }
    }

    private static String normalizeSource(String source) {
        if (source == null || source.isBlank()) {
            return "LIVE";
        }
        if (!source.equals("LIVE")) {
            throw ApiException.badRequest("INVALID_SOURCE", "当前系统仅支持本店数据");
        }
        return "LIVE";
    }

    private record Cursor(LocalDateTime time, long id) {
    }
}
