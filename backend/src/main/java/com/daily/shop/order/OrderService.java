package com.daily.shop.order;

import com.daily.shop.auth.UserPrincipal;
import com.daily.shop.common.ApiException;
import com.daily.shop.common.DeadlockRetry;
import com.daily.shop.common.TimeUtil;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Service
public class OrderService {
    private final OrderMapper orderMapper;
    private final OrderTxService orderTxService;

    public OrderService(OrderMapper orderMapper, OrderTxService orderTxService) {
        this.orderMapper = orderMapper;
        this.orderTxService = orderTxService;
    }

    public CheckoutResult checkout(long buyerId, CheckoutRequest request) {
        NormalizedItems normalized = normalize(request);
        return DeadlockRetry.run(3, () -> {
            try {
                return orderTxService.checkout(buyerId, request.requestKey(),
                        normalized.hash(), normalized.items());
            } catch (DuplicateKeyException e) {
                return orderTxService.replay(buyerId, request.requestKey(), normalized.hash());
            }
        });
    }

    public List<OrderSummary> listBuyer(long buyerId, int limit) {
        int safeLimit = clampLimit(limit);
        return orderMapper.listBuyerOrders(buyerId, safeLimit).stream().map(OrderService::toSummary).toList();
    }

    public Map<String, Object> listBuyerPage(long buyerId, int page, int limit) {
        if (page < 0) throw ApiException.badRequest("INVALID_PAGE", "page 不能为负数");
        int lim = Math.max(1, Math.min(limit <= 0 ? 20 : limit, 100));
        int p = Math.max(0, page);
        List<OrderSummary> fetched = orderMapper.listBuyerOrdersPage(buyerId, lim + 1, p * lim)
                .stream().map(OrderService::toSummary).toList();
        boolean hasMore = fetched.size() > lim;
        List<OrderSummary> items = hasMore ? new ArrayList<>(fetched.subList(0, lim)) : fetched;
        long total = orderMapper.countBuyerOrders(buyerId);
        Map<String, Object> res = new LinkedHashMap<>();
        res.put("items", items);
        res.put("totalCount", total);
        res.put("page", p);
        res.put("limit", lim);
        res.put("nextCursor", cursorOf(items, hasMore));
        return res;
    }

    private static String cursorOf(List<OrderSummary> items, boolean hasMore) {
        if (!hasMore || items.isEmpty()) return null;
        OrderSummary last = items.get(items.size() - 1);
        return last.createdAt() + "|" + last.id();
    }

    public Map<String, Object> listStaffPage(String status, String from, String to, String keyword, String cursor, int page, int limit) {
        if (status != null && !status.isBlank()
                && !Set.of("PENDING", "COMPLETED", "CANCELLED").contains(status)) {
            throw ApiException.badRequest("INVALID_STATUS", "status 仅支持 PENDING/COMPLETED/CANCELLED");
        }
        LocalDateTime fromUtc = TimeUtil.parseUtc(from);
        LocalDateTime toUtc = TimeUtil.parseUtc(to);
        if (fromUtc != null && toUtc != null && !fromUtc.isBefore(toUtc)) {
            throw ApiException.badRequest("INVALID_RANGE", "时间范围必须左闭右开");
        }
        if (page < 0) throw ApiException.badRequest("INVALID_PAGE", "page 不能为负数");
        String st = status == null || status.isBlank() ? null : status;
        int lim = Math.max(1, Math.min(limit <= 0 ? 20 : limit, 100));
        int p = Math.max(0, page);
        Long keywordId = parseKeywordOptional(keyword);
        Map<String, Object> res = new LinkedHashMap<>();
        if (keyword != null && !keyword.isBlank() && keywordId == null) {
            res.put("items", List.of()); res.put("totalCount", 0); res.put("page", p); res.put("limit", lim);
            res.put("nextCursor", null); return res;
        }
        LocalDateTime cursorAt = null; Long cursorRowId = null;
        if (cursor != null && !cursor.isBlank()) {
            String[] parts = cursor.split("\\|", 2);
            if (parts.length == 2) {
                try {
                    cursorAt = TimeUtil.parseUtc(parts[0]);
                    cursorRowId = Long.parseLong(parts[1]);
                } catch (RuntimeException e) {
                    throw ApiException.badRequest("INVALID_CURSOR", "cursor 格式无效");
                }
            } else {
                throw ApiException.badRequest("INVALID_CURSOR", "cursor 格式无效");
            }
        }
        int effectiveOffset = cursorAt != null ? 0 : p * lim;
        List<OrderSummary> fetched = orderMapper.listStaffOrdersPage(st, fromUtc, toUtc, keywordId,
                        cursorAt, cursorRowId, lim + 1, effectiveOffset)
                .stream().map(OrderService::toSummary).toList();
        boolean hasMore = fetched.size() > lim;
        List<OrderSummary> items = hasMore ? new ArrayList<>(fetched.subList(0, lim)) : fetched;
        long total = orderMapper.countStaffOrders(st, fromUtc, toUtc, keywordId);
        res.put("items", items); res.put("totalCount", total); res.put("page", p); res.put("limit", lim);
        res.put("nextCursor", cursorOf(items, hasMore));
        return res;
    }

    private static Long parseKeywordOptional(String keyword) {
        if (keyword == null || keyword.isBlank()) return null;
        String digits = keyword.trim().replaceFirst("^0+(?!$)", "");
        if (!digits.chars().allMatch(Character::isDigit)) return null;
        try { return Long.parseLong(digits); } catch (NumberFormatException e) { return null; }
    }

    public List<OrderSummary> listStaff(String status, String from, String to, String keyword, int limit) {
        if (status != null && !status.isBlank()
                && !Set.of("PENDING", "COMPLETED", "CANCELLED").contains(status)) {
            throw ApiException.badRequest("INVALID_STATUS", "status 仅支持 PENDING/COMPLETED/CANCELLED");
        }
        LocalDateTime fromUtc = TimeUtil.parseUtc(from);
        LocalDateTime toUtc = TimeUtil.parseUtc(to);
        if (fromUtc != null && toUtc != null && !fromUtc.isBefore(toUtc)) {
            throw ApiException.badRequest("INVALID_RANGE", "时间范围必须左闭右开");
        }
        Long keywordId = null;
        if (keyword != null && !keyword.isBlank()) {
            String digits = keyword.trim().replaceFirst("^0+(?!$)", "");
            if (!digits.chars().allMatch(Character::isDigit)) {
                return List.of();
            }
            try { keywordId = Long.parseLong(digits); } catch (NumberFormatException e) { return List.of(); }
        }
        return orderMapper.listStaffOrders(status == null || status.isBlank() ? null : status,
                        fromUtc, toUtc, keywordId, clampLimit(limit))
                .stream().map(OrderService::toSummary).toList();
    }

    public OrderDetail detailForBuyer(long buyerId, long orderId) {
        OrderRow order = orderMapper.findById(orderId);
        if (order == null) {
            throw ApiException.notFound("订单不存在");
        }
        if (!order.getBuyerId().equals(buyerId)) {
            throw ApiException.forbidden("只能查看自己的订单");
        }
        return toDetail(order);
    }

    public OrderDetail detailForStaff(long orderId) {
        OrderRow order = orderMapper.findById(orderId);
        if (order == null) {
            throw ApiException.notFound("订单不存在");
        }
        return toDetail(order);
    }

    public String cancel(UserPrincipal actor, long orderId) {
        return DeadlockRetry.run(3, () -> orderTxService.cancel(actor, orderId));
    }

    public Map<String, Object> staffRecords(String scope, String day, String keyword, int page, int limit) {
        if (!Set.of("pending", "completed", "cancelled").contains(scope)) {
            throw ApiException.badRequest("INVALID_SCOPE", "scope 仅支持 pending/completed/cancelled");
        }
        if (page < 0) throw ApiException.badRequest("INVALID_PAGE", "page 不能为负数");
        LocalDate d = parseStaffDay(day);
        LocalDateTime from = TimeUtil.beijingDayStartUtc(d), to = TimeUtil.beijingDayStartUtc(d.plusDays(1));
        Long keywordId = parseKeyword(keyword);
        int lim = Math.max(1, Math.min(limit <= 0 ? 20 : limit, 100));
        int off = Math.max(0, page) * lim;
        var rows = orderMapper.findStaffRecords(scope, from, to, keywordId, lim, off);
        long total = orderMapper.countStaffRecords(scope, from, to, keywordId);
        List<Map<String, Object>> items = new ArrayList<>();
        for (OrderRow o : rows) items.add(staffRowMap(o, scope.equals("pending") ? o.getCreatedAt() : o.getEventTime()));
        Map<String, Object> res = new LinkedHashMap<>();
        res.put("items", items); res.put("totalCount", total); res.put("page", page); res.put("limit", lim);
        res.put("businessDate", d.toString());
        return res;
    }

    public Map<String, Object> staffReceipts(String day, String keyword, int page, int limit) {
        if (page < 0) throw ApiException.badRequest("INVALID_PAGE", "page 不能为负数");
        LocalDate d = parseStaffDay(day);
        LocalDateTime from = TimeUtil.beijingDayStartUtc(d), to = TimeUtil.beijingDayStartUtc(d.plusDays(1));
        Long keywordId = parseKeyword(keyword);
        int lim = Math.max(1, Math.min(limit <= 0 ? 20 : limit, 100));
        int off = Math.max(0, page) * lim;
        var rows = orderMapper.findReceipts(from, to, keywordId, lim, off);
        long matched = orderMapper.countReceipts(from, to, keywordId);
        Map<String, Object> sum = orderMapper.receiptSummary(from, to, keywordId);
        List<Map<String, Object>> items = new ArrayList<>();
        for (OrderRow o : rows) {
            Map<String, Object> m = staffRowMap(o, o.getSettledAt());
            m.put("settledAmount", o.getSettledAmount() == null ? null : o.getSettledAmount().setScale(2, RoundingMode.HALF_UP).toPlainString());
            m.put("settledByName", o.getSettledByName());
            items.add(m);
        }
        Map<String, Object> res = new LinkedHashMap<>();
        res.put("items", items); res.put("totalCount", matched); res.put("page", page); res.put("limit", lim);
        res.put("businessDate", d.toString());
        res.put("dayAmount", sum.get("dayAmount")); res.put("dayCount", sum.get("dayCount"));
        res.put("matchedCount", matched);
        res.put("matchedAmount", sum.get("matchedAmount"));
        res.put("missingReceiptCount", sum.get("missingReceiptCount"));
        return res;
    }

    private Map<String, Object> staffRowMap(OrderRow o, LocalDateTime time) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", String.valueOf(o.getId())); m.put("buyerId", String.valueOf(o.getBuyerId()));
        m.put("buyerName", o.getBuyerName()); m.put("status", o.getStatus());
        m.put("totalAmount", o.getTotalAmount().setScale(2, RoundingMode.HALF_UP).toPlainString());
        m.put("createdAt", TimeUtil.formatUtc(o.getCreatedAt()));
        m.put("eventTime", TimeUtil.formatUtc(time));
        m.put("settledAt", TimeUtil.formatUtc(o.getSettledAt()));
        m.put("summary", o.getSummary()); m.put("itemCount", o.getItemCount());
        return m;
    }

    private static Long parseKeyword(String keyword) {
        if (keyword == null || keyword.isBlank()) return null;
        String digits = keyword.trim().replaceFirst("^0+(?!$)", "");
        if (!digits.chars().allMatch(Character::isDigit)) throw ApiException.badRequest("INVALID_ORDER_NO", "订单号格式不正确");
        try { return Long.parseLong(digits); } catch (NumberFormatException e) { throw ApiException.badRequest("INVALID_ORDER_NO", "订单号格式不正确"); }
    }

    public String complete(long clerkId, long orderId, BigDecimal receivedAmount) {
        return DeadlockRetry.run(3, () -> orderTxService.complete(clerkId, orderId, receivedAmount));
    }

    public Map<String, Object> staffSummary() {
        LocalDate today = LocalDate.now(TimeUtil.BEIJING);
        LocalDateTime from = TimeUtil.beijingDayStartUtc(today);
        LocalDateTime to = TimeUtil.beijingDayStartUtc(today.plusDays(1));
        Map<String, Object> summary = new java.util.LinkedHashMap<>(orderMapper.staffSummary(from, to));
        summary.put("todayDate", today.toString());
        return summary;
    }

    private OrderDetail toDetail(OrderRow order) {
        List<ItemDto> items = orderMapper.findItems(order.getId()).stream()
                .map(i -> new ItemDto(String.valueOf(i.getId()), String.valueOf(i.getProductId()),
                        i.getSkuSnapshot(), i.getNameSnapshot(),
                        i.getUnitPrice().setScale(2, RoundingMode.HALF_UP).toPlainString(), i.getQty(),
                        i.getSpecSnapshot(), i.getUnitSnapshot(), i.getImagePathSnapshot()))
                .toList();
        List<HistoryDto> history = orderMapper.findHistory(order.getId()).stream()
                .map(h -> new HistoryDto(h.getFromStatus(), h.getToStatus(),
                        String.valueOf(h.getActorId()), h.getActorName(),
                        TimeUtil.formatUtc(h.getCreatedAt())))
                .toList();
        return new OrderDetail(String.valueOf(order.getId()), String.valueOf(order.getBuyerId()),
                order.getBuyerName(), order.getStatus(),
                order.getTotalAmount().setScale(2, RoundingMode.HALF_UP).toPlainString(),
                TimeUtil.formatUtc(order.getCreatedAt()), items, history,
                TimeUtil.formatUtc(order.getSettledAt()),
                order.getSettledAmount() == null ? null
                        : order.getSettledAmount().setScale(2, RoundingMode.HALF_UP).toPlainString());
    }

    private static OrderSummary toSummary(OrderRow order) {
        return new OrderSummary(String.valueOf(order.getId()), String.valueOf(order.getBuyerId()),
                order.getBuyerName(), order.getStatus(),
                order.getTotalAmount().setScale(2, RoundingMode.HALF_UP).toPlainString(),
                TimeUtil.formatUtc(order.getCreatedAt()),
                order.getItemCount() == null ? 0 : order.getItemCount());
    }

    private static LocalDate parseStaffDay(String day) {
        if (day == null || day.isBlank()) return LocalDate.now(TimeUtil.BEIJING);
        try { return LocalDate.parse(day.trim()); }
        catch (java.time.format.DateTimeParseException e) {
            throw ApiException.badRequest("INVALID_DAY", "日期格式应为 YYYY-MM-DD");
        }
    }

    private static int clampLimit(int limit) {
        if (limit <= 0) {
            return 20;
        }
        return Math.min(limit, 100);
    }

    // ------------------------------------------------------------------
    // 请求规范化与幂等摘要
    // ------------------------------------------------------------------
    static NormalizedItems normalize(CheckoutRequest request) {
        if (request.requestKey() == null || request.requestKey().isBlank()
                || request.requestKey().length() > 64) {
            throw ApiException.badRequest("INVALID_REQUEST_KEY", "requestKey 必填且不超过 64 字符");
        }
        if (request.items() == null || request.items().isEmpty()) {
            throw ApiException.badRequest("EMPTY_ITEMS", "结算明细不能为空");
        }
        List<NormalizedItem> items = new ArrayList<>();
        Set<Long> seen = new HashSet<>();
        for (CheckoutRequest.Item item : request.items()) {
            if (item == null || item.cartItemId() == null || item.cartItemId().isBlank()) {
                throw ApiException.badRequest("INVALID_ITEM", "cartItemId 不能为空");
            }
            String raw = item.cartItemId().trim();
            if (!raw.chars().allMatch(Character::isDigit)) {
                throw ApiException.badRequest("INVALID_ITEM", "cartItemId 必须是十进制整数");
            }
            String normalizedId = raw.replaceFirst("^0+(?!$)", "");
            long id;
            try {
                id = Long.parseLong(normalizedId);
            } catch (NumberFormatException e) {
                throw ApiException.badRequest("INVALID_ITEM", "cartItemId 超出 BIGINT 范围");
            }
            if (id <= 0) {
                throw ApiException.badRequest("INVALID_ITEM", "cartItemId 必须为正整数");
            }
            if (item.version() == null || item.version() < 0) {
                throw ApiException.badRequest("INVALID_ITEM", "version 必须为非负整数");
            }
            if (!seen.add(id)) {
                throw ApiException.badRequest("DUPLICATE_ITEM", "同一 cartItemId 不能重复出现");
            }
            items.add(new NormalizedItem(id, normalizedId, item.version()));
        }
        items.sort(Comparator.comparingLong(NormalizedItem::id));
        StringBuilder json = new StringBuilder("[");
        for (int i = 0; i < items.size(); i++) {
            if (i > 0) {
                json.append(',');
            }
            json.append("[\"").append(items.get(i).idText()).append("\",")
                    .append(items.get(i).version()).append(']');
        }
        json.append(']');
        return new NormalizedItems(List.copyOf(items), sha256(json.toString()));
    }

    private static String sha256(String value) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] bytes = digest.digest(value.getBytes(StandardCharsets.UTF_8));
            StringBuilder hex = new StringBuilder(64);
            for (byte b : bytes) {
                hex.append(Character.forDigit((b >> 4) & 0xF, 16));
                hex.append(Character.forDigit(b & 0xF, 16));
            }
            return hex.toString();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    record NormalizedItem(long id, String idText, int version) {
    }

    record NormalizedItems(List<NormalizedItem> items, String hash) {
    }

    // ------------------------------------------------------------------
    // 请求 / 响应 DTO
    // ------------------------------------------------------------------
    public record CheckoutRequest(
            @NotBlank @Size(max = 64) String requestKey,
            @NotEmpty @Valid List<Item> items) {
        public record Item(@NotBlank String cartItemId,
                           @NotNull @Min(0) Integer version) {
        }
    }

    public record CheckoutResult(String id, String status, String total) {
    }

    public record OrderSummary(String id, String buyerId, String buyerName, String status,
                               String totalAmount, String createdAt, int itemCount) {
    }

    public record OrderDetail(String id, String buyerId, String buyerName, String status,
                              String totalAmount, String createdAt, List<ItemDto> items,
                              List<HistoryDto> history, String settledAt, String settledAmount) {
    }

    public record ItemDto(String id, String productId, String sku, String name,
                          String unitPrice, int qty, String spec, String unit, String imageUrl) {
    }

    public record HistoryDto(String fromStatus, String toStatus, String actorId,
                             String actorName, String createdAt) {
    }
}
