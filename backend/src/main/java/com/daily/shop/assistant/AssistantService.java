package com.daily.shop.assistant;

import com.daily.shop.catalog.ProductMapper;
import com.daily.shop.catalog.ProductRow;
import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Service
public class AssistantService {
    private static final Logger log = LoggerFactory.getLogger(AssistantService.class);
    private final AssistantModelClient modelClient;
    private final AssistantToolService toolService;
    private final ProductMapper productMapper;

    public AssistantService(AssistantModelClient modelClient, AssistantToolService toolService,
                            ProductMapper productMapper) {
        this.modelClient = modelClient;
        this.toolService = toolService;
        this.productMapper = productMapper;
    }

    public Map<String, Object> query(String question, String source) {
        return query(question, source, null, null);
    }

    public Map<String, Object> query(String question, String source, String contextFrom, String contextTo) {
        return query(question, source, contextFrom, contextTo, null, null);
    }

    public Map<String, Object> query(String question, String source, String contextFrom, String contextTo,
                                     String contextEventType, String contextItemKey) {
        if (question == null || question.isBlank() || question.length() > 500) {
            throw ApiException.badRequest("INVALID_QUESTION", "问题必填且不超过 500 字符");
        }
        String src = "LIVE";
        if (source != null && !source.isBlank() && !"LIVE".equals(source)) {
            throw ApiException.badRequest("INVALID_SOURCE", "仅支持本店数据 LIVE");
        }
        if (!modelClient.configured()) {
            return ruleQuery(question, src, contextFrom, contextTo, contextEventType, contextItemKey);
        }
        try {
            AssistantModelClient.ModelReply reply = modelClient.converse(question, src);
            if (reply.error() != null) return degraded(reply.error(), reply.answer());
            if (reply.execution() != null) {
                String answer = reply.answer() != null ? reply.answer() : templateAnswer(reply.execution());
                return response(answer, reply.tool(), reply.execution().filters(),
                        reply.execution().rows(), "model", false, null,
                        reply.execution().sql(), reply.execution().params());
            }
            if (reply.answer() != null) {
                return response(reply.answer(), null, Map.of(), List.of(), "model", false, null, null, List.of());
            }
            return degraded("MODEL_EMPTY_ANSWER", "模型未返回可用回答");
        } catch (AssistantModelClient.ModelException e) {
            log.warn("assistant model failed: code={} message={}", e.code(), e.getMessage());
            return degraded(e.code(), "AI 助手暂时不可用，可继续使用常规统计页面（概览/明细）。");
        } catch (Exception e) {
            log.error("assistant failed", e);
            return degraded("ASSISTANT_ERROR", "AI 助手处理失败，可继续使用常规统计页面。");
        }
    }

    private Map<String, Object> ruleQuery(String question, String source, String ctxFrom, String ctxTo,
                                          String contextEventType, String contextItemKey) {
        RuleBasedPlanner.Plan plan = RuleBasedPlanner.plan(question, source, ctxFrom, ctxTo);
        if (plan.tool() != null && !plan.args().containsKey("type")
                && contextEventType != null && !contextEventType.isBlank()
                && java.util.Set.of("pv", "fav", "cart", "buy").contains(contextEventType)) {
            plan.args().put("type", contextEventType);
        }
        if (plan.tool() == null) {
            return response(plan.answer(), null, plan.args(), List.of(), "rule", false, null, null, List.of());
        }
        List<ProductRow> active = productMapper.findActive(null, null, null, null);
        Map<String, String> activeNames = new LinkedHashMap<>();
        for (ProductRow p : active) activeNames.put(String.valueOf(p.getId()), p.getName());
        List<ProductRow> matched = matchProducts(question, active);
        if (matched.isEmpty() && contextItemKey != null && !contextItemKey.isBlank()) {
            for (ProductRow p : active) {
                if (String.valueOf(p.getId()).equals(contextItemKey.trim())) { matched.add(p); break; }
            }
        }
        String tool = plan.tool();
        boolean productSensitive = "countByType".equals(tool) || "completedSales".equals(tool) || "topProducts".equals(tool);
        if (matched.isEmpty() && productSensitive && looksLikeUnknownProduct(question)) {
            return response("本店未找到您提到的商品，请确认商品名称后再查询（例如：抽纸、洗衣液、洗洁精）。",
                    null, Map.of("source", "LIVE"), List.of(), "rule", false, null, null, List.of());
        }
        Map<String, Object> base = new LinkedHashMap<>(plan.args());
        boolean multiProductTool = "countByType".equals(tool) || "completedSales".equals(tool)
                || "topProducts".equals(tool) || "purchasePeaks".equals(tool);
        if (matched.isEmpty()) {
            AssistantToolService.ToolExecution exec = toolService.execute(tool, base);
            enrichRows(exec.rows(), activeNames);
            return response(templateAnswer(exec), exec.tool(), exec.filters(), exec.rows(), "rule", false,
                    null, exec.sql(), exec.params());
        }
        if (!multiProductTool) {
            Map<String, Object> one = new LinkedHashMap<>(base);
            ProductRow p = matched.get(0);
            one.put("itemKey", String.valueOf(p.getId()));
            one.put("productName", p.getName());
            AssistantToolService.ToolExecution exec = toolService.execute(tool, one);
            enrichRows(exec.rows(), activeNames);
            return response(templateAnswer(exec), exec.tool(), exec.filters(), exec.rows(), "rule", false,
                    null, exec.sql(), exec.params());
        }
        List<Map<String, Object>> combined = new ArrayList<>();
        List<Map<String, Object>> perProduct = new ArrayList<>();
        String windowText = "";
        for (ProductRow p : matched) {
            Map<String, Object> one = new LinkedHashMap<>(base);
            one.put("itemKey", String.valueOf(p.getId()));
            one.put("productName", p.getName());
            AssistantToolService.ToolExecution exec = toolService.execute(tool, one);
            windowText = windowLabel(exec.filters());
            List<Map<String, Object>> rows = new ArrayList<>();
            for (Map<String, Object> r : exec.rows()) {
                Map<String, Object> row = new LinkedHashMap<>(r);
                row.put("productName", p.getName());
                rows.add(row);
            }
            if ("completedSales".equals(tool) || "topProducts".equals(tool)) {
                if (!rows.isEmpty()) perProduct.add(rows.get(0));
            } else {
                perProduct.add(Map.of("productName", p.getName(), "rows", rows));
            }
            combined.addAll(rows);
        }
        Map<String, Object> filters = new LinkedHashMap<>(base);
        filters.put("productNames", matched.stream().map(ProductRow::getName).toList());
        // all-store comparison for product count queries
        if ("countByType".equals(tool)) {
            AssistantToolService.ToolExecution all = toolService.execute(tool, base);
            for (Map<String, Object> r : all.rows()) {
                Map<String, Object> row = new LinkedHashMap<>(r);
                row.put("productName", "全店");
                combined.add(row);
            }
            filters.putAll(all.filters());
            filters.put("productNames", matched.stream().map(ProductRow::getName).toList());
            String answer = multiProductAnswer(tool, perProduct, all, matched, base, windowText);
            return response(answer, tool, filters, combined, "rule", false, null, all.sql(), all.params());
        }
        String answer = multiProductAnswer(tool, perProduct, null, matched, base, windowText);
        AssistantToolService.ToolExecution first = toolService.execute(tool, withItem(base, matched.get(0)));
        return response(answer, tool, filters, combined, "rule", false, null, first.sql(), first.params());
    }

    private static Map<String, Object> withItem(Map<String, Object> base, ProductRow p) {
        Map<String, Object> m = new LinkedHashMap<>(base);
        m.put("itemKey", String.valueOf(p.getId()));
        m.put("productName", p.getName());
        return m;
    }

    private String multiProductAnswer(String tool, List<Map<String, Object>> perProduct,
                                      AssistantToolService.ToolExecution all, List<ProductRow> matched,
                                      Map<String, Object> base, String window) {
        Object typeObj = base.get("type");
        String typeText = typeObj == null ? "全部行为" : typeLabel(String.valueOf(typeObj));
        if ("countByType".equals(tool)) {
            StringBuilder sb = new StringBuilder(window + "（北京时间）本店行为中，");
            for (int i = 0; i < perProduct.size(); i++) {
                Map<String, Object> p = perProduct.get(i);
                if (i > 0) sb.append("；");
                sb.append(p.get("productName")).append(typeText).append(" ");
                sb.append(behaviorCount(p, typeObj)).append(" 次");
            }
            if (all != null) {
                int i = 0;
                for (Map<String, Object> r : all.rows()) {
                    if (i++ > 0) sb.append("，");
                    else sb.append("；全店");
                    sb.append(typeLabel(String.valueOf(r.get("eventType")))).append(" ")
                            .append(r.get("count")).append(" 次");
                }
            }
            return sb.append("。").toString();
        }
        if ("completedSales".equals(tool)) {
            StringBuilder sb = new StringBuilder(window + "（北京时间）按完成收款统计：");
            if (perProduct.isEmpty()) {
                for (int i = 0; i < matched.size(); i++) {
                    if (i > 0) sb.append("；");
                    sb.append(matched.get(i).getName()).append(" 暂无完成收款记录");
                }
            }
            for (int i = 0; i < perProduct.size(); i++) {
                Map<String, Object> p = perProduct.get(i);
                if (i > 0) sb.append("；");
                appendSales(sb, p);
            }
            return sb.append("。").toString();
        }
        if ("topProducts".equals(tool)) {
            StringBuilder sb = new StringBuilder(window + "（北京时间）热门商品：");
            for (int i = 0; i < perProduct.size(); i++) {
                Map<String, Object> p = perProduct.get(i);
                if (i > 0) sb.append("；");
                sb.append(p.get("productName")).append(" ").append(p.get("count")).append(" 次");
            }
            return sb.append("。").toString();
        }
        // purchasePeaks for multiple products: summarize each peak from rows
        StringBuilder sb = new StringBuilder(window + "（北京时间）时段高峰：");
        for (int i = 0; i < perProduct.size(); i++) {
            Map<String, Object> p = perProduct.get(i);
            if (i > 0) sb.append("；");
            @SuppressWarnings("unchecked")
            List<Map<String, Object>> rows = (List<Map<String, Object>>) p.get("rows");
            long total = 0, peak = 0; int hour = 0;
            for (Map<String, Object> r : rows) {
                long c = ((Number) r.get("count")).longValue(); total += c;
                int h = ((Number) r.get("hour")).intValue();
                if (c > peak) { peak = c; hour = h; }
            }
            sb.append(p.get("productName")).append(" 高峰 ").append(hour).append(":00-").append(hour + 1)
                    .append(":00（").append(peak).append(" 次，合计 ").append(total).append(" 次）");
        }
        return sb.append("。").toString();
    }

    private static Object behaviorCount(Map<String, Object> p, Object typeObj) {
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> rows = (List<Map<String, Object>>) p.get("rows");
        if (rows != null) {
            long sum = 0;
            for (Map<String, Object> r : rows) {
                if (typeObj == null || String.valueOf(typeObj).equals(String.valueOf(r.get("eventType")))) {
                    sum += ((Number) r.get("count")).longValue();
                }
            }
            return sum;
        }
        return p.getOrDefault("count", 0);
    }

    private List<ProductRow> matchProducts(String question, List<ProductRow> active) {
        List<ProductRow> sorted = new ArrayList<>(active);
        sorted.sort(Comparator.comparingInt((ProductRow p) -> p.getName() == null ? 0 : p.getName().length()).reversed());
        String masked = question;
        List<ProductRow> matched = new ArrayList<>();
        for (ProductRow p : sorted) {
            if (p.getName() != null && !p.getName().isBlank() && masked.contains(p.getName())) {
                matched.add(p);
                masked = masked.replace(p.getName(), " ");
            }
        }
        return matched;
    }

    private static boolean looksLikeUnknownProduct(String question) {
        String rest = question;
        rest = rest.replaceAll("\\d{4}\\s*年\\s*\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日", " ");
        rest = rest.replaceAll("\\d{4}-\\d{1,2}-\\d{1,2}", " ");
        rest = rest.replaceAll("\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日", " ");
        String[] stop = {"最近", "这七天", "七天", "七天", "30天", "页面", "显示", "日期", "统计", "时间", "期间",
                "本店", "全店", "所有", "全部", "各商品", "商品", "分别", "一共", "多少次", "几次", "多少", "件数",
                "加入购物车", "购物车", "加购", "收藏", "购买", "下单", "浏览", "查看", "访问", "售出", "卖出",
                "销量", "成交", "完成收款", "实际", "行为", "记录", "次数", "哪些", "哪款", "哪个", "热门", "排行",
                "高峰", "时段", "小时", "几点", "类目", "分类", "品类", "趋势", "每天", "每日", "最多", "最少",
                "和", "与", "以及", "分别", "的", "了", "在", "中", "里", "被", "把", "请", "问", "一下", "查", "看", "个", "款", "种"};
        for (String w : stop) rest = rest.replace(w, " ");
        rest = rest.replaceAll("[\\p{Punct}\\s，。？！、；：（）()【】\\[\\]“”\"'0-9]+", "");
        return rest.codePoints().anyMatch(cp -> Character.UnicodeScript.of(cp) == Character.UnicodeScript.HAN) && rest.length() >= 2;
    }

    private static void enrichRows(List<Map<String, Object>> rows, Map<String, String> names) {
        for (Map<String, Object> r : rows) {
            Object key = r.get("itemKey") != null ? r.get("itemKey") : r.get("productId");
            if (key != null && names.containsKey(String.valueOf(key))) {
                r.put("productName", names.get(String.valueOf(key)));
            }
        }
    }

    private Map<String, Object> degraded(String code, String hint) {
        return response(hint == null ? "AI 助手暂时不可用。" : hint, null, Map.of(), List.of(),
                modelClient.configured() ? "model" : "rule", true, code, null, List.of());
    }

    private Map<String, Object> response(String answer, String tool, Map<String, Object> filters,
                                         List<Map<String, Object>> rows, String engine,
                                         boolean degraded, String error, String sql, List<Object> params) {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("answer", answer);
        data.put("tool", tool);
        data.put("filters", filters);
        data.put("rows", rows);
        data.put("asOf", TimeUtil.formatUtc(TimeUtil.nowUtc()));
        data.put("engine", engine);
        data.put("degraded", degraded);
        if (error != null) data.put("error", error);
        if (sql != null) { data.put("sql", sql); data.put("params", params); }
        return data;
    }

    private static String typeLabel(String t) {
        return switch (t) { case "pv" -> "浏览"; case "fav" -> "收藏"; case "cart" -> "加购"; case "buy" -> "购买"; default -> "全部行为"; };
    }

    private static String windowLabel(Map<String, Object> filters) {
        try {
            java.time.LocalDateTime f = TimeUtil.parseUtc(String.valueOf(filters.get("from")));
            java.time.LocalDateTime tt = TimeUtil.parseUtc(String.valueOf(filters.get("to")));
            java.time.LocalDateTime last = tt.minusNanos(1_000_000L);
            return TimeUtil.beijingDate(f) + (TimeUtil.beijingDate(f).equals(TimeUtil.beijingDate(last)) ? "" : " 至 " + TimeUtil.beijingDate(last));
        } catch (Exception ex) {
            return "所选时间";
        }
    }

    private static String money(Object v) {
        if (v == null) return "0.00";
        return new BigDecimal(String.valueOf(v)).setScale(2, RoundingMode.HALF_UP).toPlainString();
    }

    private static void appendSales(StringBuilder sb, Map<String, Object> p) {
        if (p.containsKey("settledLines")) {
            sb.append(p.get("productName") == null ? "" : p.get("productName"));
            sb.append(" 完成收款 ").append(p.get("settledLines")).append(" 行，共 ")
                    .append(p.get("soldUnits")).append(" 件，").append(money(p.get("salesAmount"))).append(" 元");
            if (p.get("buyEvents") != null) {
                sb.append("；另有下单购买行为 ").append(p.get("buyEvents")).append(" 条（单列，不扣除取消或未完成）");
            }
        } else {
            sb.append(p.get("productName") == null ? "商品" : p.get("productName"));
            sb.append(" 暂无完成收款记录");
        }
    }

    private static String templateAnswer(AssistantToolService.ToolExecution execution) {
        List<Map<String, Object>> rows = execution.rows();
        Map<String, Object> filters = execution.filters();
        String window = windowLabel(filters);
        String meta = "数据来源：本店行为，统计时间：" + window + "（北京时间）";
        return switch (execution.tool()) {
            case "countByType" -> {
                if (rows.isEmpty()) yield meta + " 内没有匹配的行为记录。";
                StringBuilder sb = new StringBuilder(meta + "：");
                for (int i = 0; i < rows.size(); i++) {
                    if (i > 0) sb.append("，");
                    String et = String.valueOf(rows.get(i).get("eventType"));
                    sb.append(typeLabel(et)).append(" ").append(rows.get(i).get("count")).append(" 次");
                }
                yield sb.append("。").toString();
            }
            case "trendByDay" -> {
                long days = rows.stream().map(r -> r.get("date")).distinct().count();
                yield meta + "，已按北京时间自然日统计 " + days + " 天，共返回 " + rows.size() + " 行（缺失日期已补 0）。";
            }
            case "topCategories" -> {
                if (rows.isEmpty()) yield meta + " 内没有类目记录。";
                StringBuilder sb = new StringBuilder(meta + "，热门类目前 " + rows.size() + "：");
                for (int i = 0; i < rows.size(); i++) {
                    if (i > 0) sb.append("；");
                    sb.append(rows.get(i).get("categoryKey")).append("（").append(rows.get(i).get("count")).append(" 次）");
                }
                yield sb.append("。").toString();
            }
            case "topProducts" -> {
                if (rows.isEmpty()) yield meta + " 内没有商品行为记录。";
                StringBuilder sb = new StringBuilder(meta + "，热门商品前 " + rows.size() + "：");
                for (int i = 0; i < rows.size(); i++) {
                    if (i > 0) sb.append("；");
                    Map<String, Object> r = rows.get(i);
                    sb.append(r.get("productName") != null ? r.get("productName") : ("商品 " + r.get("itemKey")))
                            .append("（").append(r.get("count")).append(" 次）");
                }
                yield sb.append("。").toString();
            }
            case "completedSales" -> {
                if (rows.isEmpty()) yield meta + " 内没有完成收款记录。";
                StringBuilder sb = new StringBuilder(meta + "，按完成收款统计：");
                for (int i = 0; i < rows.size(); i++) {
                    if (i > 0) sb.append("；");
                    appendSales(sb, rows.get(i));
                }
                yield sb.append("。").toString();
            }
            case "purchasePeaks" -> {
                Object total = filters.getOrDefault("total", 0);
                Object peak = filters.getOrDefault("peakHour", 0);
                Object peakCount = filters.getOrDefault("peakCount", 0);
                int h = peak instanceof Number ? ((Number) peak).intValue() : 0;
                yield meta + "，全部行为合计 " + total + " 次，高峰时段为 " + String.format("%02d:00-%02d:00", h, (h + 1) % 24)
                        + "（" + peakCount + " 次，并列时取最早小时，完整 24 小时见明细）。";
            }
            default -> "已完成统计。";
        };
    }
}
