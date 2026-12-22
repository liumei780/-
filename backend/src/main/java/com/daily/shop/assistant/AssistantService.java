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
    private final AssistantRuleEngine ruleEngine;

    public AssistantService(AssistantModelClient modelClient, AssistantToolService toolService,
                            ProductMapper productMapper) {
        this.modelClient = modelClient;
        this.toolService = toolService;
        this.productMapper = productMapper;
        this.ruleEngine = new AssistantRuleEngine(productMapper, toolService);
    }

    public Map<String, Object> query(String question, String source) {
        return query(question, source, null, null);
    }

    public Map<String, Object> query(String question, String source, String contextFrom, String contextTo) {
        return query(question, source, contextFrom, contextTo, null, null, null, null, null);
    }

    public Map<String, Object> query(String question, String source, String contextFrom, String contextTo,
                                     String contextEventType, String contextItemKey) {
        return query(question, source, contextFrom, contextTo, contextEventType, contextItemKey, null, null, null);
    }

    public Map<String, Object> query(String question, String source, String contextFrom, String contextTo,
                                     String contextEventType, String contextItemKey,
                                     String contextCategoryKey, String contextSubjectKey, Integer contextHour) {
        return query(question, source, contextFrom, contextTo, contextEventType, contextItemKey,
                contextCategoryKey, contextSubjectKey, contextHour, null);
    }

    public Map<String, Object> query(String question, String source, String contextFrom, String contextTo,
                                     String contextEventType, String contextItemKey,
                                     String contextCategoryKey, String contextSubjectKey, Integer contextHour,
                                     Map<String, Object> conversation) {
        if (question == null || question.isBlank() || question.length() > 500) {
            throw ApiException.badRequest("INVALID_QUESTION", "问题必填且不超过 500 字符");
        }
        String src = "LIVE";
        if (source != null && !source.isBlank() && !"LIVE".equals(source)) {
            throw ApiException.badRequest("INVALID_SOURCE", "仅支持本店数据 LIVE");
        }
        if (!modelClient.configured()) {
            return ruleEngine.query(question, contextFrom, contextTo, contextEventType, contextItemKey,
                    contextCategoryKey, contextSubjectKey, contextHour, conversation);
        }
        try {
            java.util.Map<String, Object> modelContext = new LinkedHashMap<>();
            modelContext.put("from", contextFrom); modelContext.put("to", contextTo);
            modelContext.put("eventType", contextEventType); modelContext.put("itemKey", contextItemKey);
            modelContext.put("categoryKey", contextCategoryKey); modelContext.put("subjectKey", contextSubjectKey);
            modelContext.put("hour", contextHour);
            if (conversation != null) modelContext.put("conversation", conversation);
            java.util.List<java.util.Map<String, Object>> catalog = new ArrayList<>();
            for (ProductRow p : productMapper.findActive(null, null, null, null)) {
                java.util.Map<String, Object> c = new LinkedHashMap<>();
                c.put("id", p.getId()); c.put("name", p.getName()); c.put("categoryId", p.getCategoryId());
                catalog.add(c);
            }
            modelContext.put("catalog", catalog);
            java.util.List<java.util.Map<String, Object>> cats = new ArrayList<>();
            for (com.daily.shop.catalog.CategoryRow c : productMapper.findCategories()) {
                java.util.Map<String, Object> cm = new LinkedHashMap<>();
                cm.put("id", c.getId()); cm.put("name", c.getName());
                cats.add(cm);
            }
            modelContext.put("categories", cats);
            java.util.List<ProductRow> activeForModel = productMapper.findActive(null, null, null, null);
            java.util.List<ProductRow> matchedForModel = AssistantRuleEngine.findProductsInOrder(question, activeForModel);
            String unknownForModel = AssistantRuleEngine.extractUnknown(question, activeForModel, productMapper.findCategories());
            if (matchedForModel.isEmpty() && !unknownForModel.isEmpty()) {
                return response("本店未找到商品“" + unknownForModel + "”，请确认商品名称后再查询（例如：抽纸、洗衣液、洗洁精）；不会用页面筛选商品或全店数据替代。",
                        null, new LinkedHashMap<>(Map.of("source", "LIVE")), List.of(), "model", false, null, null, List.of());
            }
            if (!unknownForModel.isEmpty()) modelContext.put("explicitUnknownProducts", unknownForModel);
            AssistantModelClient.ModelReply reply = modelClient.converse(question, src, modelContext);
            if (reply.error() != null) return degraded(reply.error(), reply.answer());
            if (reply.execution() != null) {
                AssistantToolService.ToolExecution executed = enrichModelExecution(
                        reply.execution(), activeForModel, productMapper.findCategories());
                String answer = reply.answer() != null ? reply.answer() : templateAnswer(executed);
                Map<String, Object> out = response(answer, reply.tool(), executed.filters(),
                        executed.rows(), "model", false, null,
                        executed.sql(), executed.params());
                out.put("context", buildModelContext(question, reply.tool(), executed, modelContext, conversation));
                return out;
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

    // Rule mode is delegated to AssistantRuleEngine (same six whitelisted read-only tools).

    private static Map<String, Object> withItem(Map<String, Object> base, ProductRow p) {
        Map<String, Object> m = new LinkedHashMap<>(base);
        m.put("itemKey", String.valueOf(p.getId()));
        m.put("productName", p.getName());
        return m;
    }

    private String multiProductAnswer(String tool, List<Map<String, Object>> perProduct,
                                      AssistantToolService.ToolExecution all, List<ProductRow> matched,
                                      Map<String, Object> base, String window) {
        window = window + scopeSuffix(base);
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

    private static String unknownProductText(String question, List<ProductRow> active) {
        List<ProductRow> sorted = new ArrayList<>(active);
        sorted.sort(Comparator.comparingInt((ProductRow p) -> p.getName() == null ? 0 : p.getName().length()).reversed());
        String rest = question;
        for (ProductRow p : sorted) if (p.getName() != null && !p.getName().isBlank()) rest = rest.replace(p.getName(), " ");
        rest = rest.replaceAll("\\d{4}\\s*年\\s*\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日", " ")
                .replaceAll("\\d{4}-\\d{1,2}-\\d{1,2}", " ")
                .replaceAll("\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日", " ");
        String[] stop = {"最近", "这七天", "七天", "30天", "页面", "显示", "日期", "统计", "时间", "期间", "本店", "全店",
                "所有", "全部", "各商品", "商品", "分别", "一共", "多少次", "几次", "多少", "件数", "加入购物车", "购物车",
                "加购", "收藏", "购买量", "购买", "下单", "浏览", "查看", "访问", "售出", "卖出", "销量", "成交", "完成收款",
                "实际", "行为", "记录", "次数", "哪些", "哪款", "哪个", "热门", "排行", "高峰", "时段", "小时", "几点", "类目",
                "分类", "品类", "趋势", "每天", "每日", "最多", "最少", "最高", "卖得", "卖得最多", "哪款商品", "哪个商品", "哪个分类", "哪个时段", "三个", "两个", "一个", "几个", "几个商品",
                "和", "与", "以及", "的", "了", "在", "中", "里", "被", "把", "请", "问", "一下", "查", "看", "个", "款", "种"};
        for (String w : stop) rest = rest.replace(w, " ");
        rest = rest.replaceAll("[\\p{Punct}\\s，。？！、；：（）()【】\\[\\]“”\"'0-9]+", "");
        return rest.length() >= 2 ? rest : "";
    }

    private static void enrichRows(List<Map<String, Object>> rows, Map<String, String> names) {
        for (Map<String, Object> r : rows) {
            Object key = r.get("itemKey") != null ? r.get("itemKey") : r.get("productId");
            if (key != null && names.containsKey(String.valueOf(key))) {
                r.put("productName", names.get(String.valueOf(key)));
            }
        }
    }

    private AssistantToolService.ToolExecution enrichModelExecution(
            AssistantToolService.ToolExecution ex, List<ProductRow> products,
            List<com.daily.shop.catalog.CategoryRow> cats) {
        Map<String, String> pnames = new LinkedHashMap<>();
        for (ProductRow p : products) pnames.put(String.valueOf(p.getId()), p.getName());
        Map<String, String> cnames = new LinkedHashMap<>();
        for (com.daily.shop.catalog.CategoryRow c : cats) cnames.put(String.valueOf(c.getId()), c.getName());
        List<Map<String, Object>> enriched = new ArrayList<>();
        Map<String, Object> filters = ex.filters() == null ? Map.of() : ex.filters();
        for (Map<String, Object> source : ex.rows()) {
            Map<String, Object> row = new LinkedHashMap<>(source);
            if ("completedSales".equals(ex.tool()) && row.get("productId") != null) {
                String n = pnames.get(String.valueOf(row.get("productId")));
                if (n != null) row.put("productName", n);
            } else if ("topProducts".equals(ex.tool()) && row.get("itemKey") != null) {
                String n = pnames.get(String.valueOf(row.get("itemKey")));
                if (n != null) row.put("productName", n);
            } else if ("countByType".equals(ex.tool())) {
                if (filters.get("itemKey") != null) {
                    String n = pnames.get(String.valueOf(filters.get("itemKey")));
                    if (n != null) row.put("productName", n);
                }
                if (Boolean.TRUE.equals(filters.get("distinctSubject"))) row.put("unit", "人");
            } else if ("topCategories".equals(ex.tool()) && row.get("categoryKey") != null) {
                if (row.get("categoryName") == null) {
                    String n = cnames.get(String.valueOf(row.get("categoryKey")));
                    if (n != null) row.put("categoryName", n);
                }
            }
            enriched.add(row);
        }
        return new AssistantToolService.ToolExecution(ex.tool(), ex.filters(), enriched, ex.sql(), ex.params());
    }

    private Map<String, Object> buildModelContext(String question, String tool,
            AssistantToolService.ToolExecution execution, Map<String, Object> modelContext,
            Map<String, Object> conversation) {
        Map<String, Object> filters = execution.filters() == null ? Map.of() : execution.filters();
        Map<String, Object> c = new LinkedHashMap<>();
        Object from = filters.get("from") != null ? filters.get("from") : modelContext.get("from");
        Object to = filters.get("to") != null ? filters.get("to") : modelContext.get("to");
        if (from != null) c.put("from", from);
        if (to != null) c.put("to", to);
        if (filters.get("type") != null) c.put("type", filters.get("type"));
        else if (modelContext.get("eventType") != null) c.put("type", modelContext.get("eventType"));
        if (filters.get("categoryKey") != null) c.put("categoryKey", filters.get("categoryKey"));
        if (filters.get("subjectKey") != null) c.put("subjectKey", filters.get("subjectKey"));
        if (filters.get("hour") != null) c.put("hour", filters.get("hour"));
        boolean explicitDate = question.contains("今天") || question.contains("昨天") || question.contains("前天") || question.contains("近7天") || question.contains("最近7天") || question.contains("近30天") || question.contains("最近30天") || question.matches(".*[0-9]{4}.*");
        c.put("explicitDate", explicitDate);
        List<ProductRow> matched = AssistantRuleEngine.findProductsInOrder(question, productMapper.findActive(null, null, null, null));
        List<Integer> pids = new ArrayList<>();
        Map<String, Object> pnames = new LinkedHashMap<>();
        for (ProductRow p : matched) { pids.add(p.getId().intValue()); pnames.put(String.valueOf(p.getId()), p.getName()); }
        if (pids.isEmpty() && modelContext.get("itemKey") != null) {
            String ik = String.valueOf(modelContext.get("itemKey"));
            for (ProductRow p : productMapper.findActive(null, null, null, null)) if (String.valueOf(p.getId()).equals(ik)) { pids.add(p.getId().intValue()); pnames.put(ik, p.getName()); }
        }
        if (pids.isEmpty() && filters.get("itemKey") != null) {
            String ik = String.valueOf(filters.get("itemKey"));
            for (ProductRow p : productMapper.findActive(null, null, null, null)) if (String.valueOf(p.getId()).equals(ik)) { pids.add(p.getId().intValue()); pnames.put(ik, p.getName()); }
        }
        if (!pids.isEmpty()) { c.put("productIds", pids); c.put("productNames", pnames); }
        List<Integer> recent = new ArrayList<>();
        Object prev = conversation == null ? null : (conversation.get("recentProductIds") != null ? conversation.get("recentProductIds") : conversation.get("productIds"));
        if (prev instanceof List<?> list) for (Object o : list) { try { int id = Integer.parseInt(String.valueOf(o)); if (!recent.contains(id)) recent.add(id); } catch (Exception ignored) {} }
        for (Integer id : pids) if (!recent.contains(id)) recent.add(id);
        if (recent.size() > 2) recent = recent.subList(recent.size() - 2, recent.size());
        if (!recent.isEmpty()) c.put("recentProductIds", recent);
        String metric = "count";
        if ("completedSales".equals(tool)) {
            Object sb = filters.get("sortBy");
            boolean amount = "salesAmount".equals(String.valueOf(sb)) || question.contains("销售额") || question.contains("多少钱") || question.contains("卖了多少钱") || question.contains("实收");
            metric = amount ? "salesAmount" : "salesUnits";
            c.put("type", "buy");
        } else if ("countByType".equals(tool)) {
            metric = Boolean.TRUE.equals(filters.get("distinctSubject")) ? "people" : "count";
        } else if ("topProducts".equals(tool) || "topCategories".equals(tool)) metric = "ranking";
        else if ("purchasePeaks".equals(tool)) metric = "peak";
        else if ("trendByDay".equals(tool)) metric = "trend";
        c.put("metric", metric);
        return c;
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

    private String categoryName(String key) {
        for (com.daily.shop.catalog.CategoryRow c : productMapper.findCategories()) {
            if (String.valueOf(c.getId()).equals(String.valueOf(key))) return c.getName();
        }
        return "分类 " + key;
    }

    private String scopeSuffix(Map<String, Object> filters) {
        StringBuilder sb = new StringBuilder();
        if (filters.get("type") != null) sb.append("，行为：").append(typeLabel(String.valueOf(filters.get("type"))));
        if (filters.get("categoryKey") != null) sb.append("，分类：").append(categoryName(String.valueOf(filters.get("categoryKey"))));
        if (filters.get("itemKey") != null) sb.append("，商品编号：").append(filters.get("itemKey"));
        if (filters.get("subjectKey") != null) sb.append("，用户：").append(filters.get("subjectKey"));
        if (filters.get("hour") != null) sb.append("，").append(String.format("%02d", ((Number) filters.get("hour")).intValue())).append(" 时时段");
        return sb.toString();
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

    private String templateAnswer(AssistantToolService.ToolExecution execution) {
        List<Map<String, Object>> rows = execution.rows();
        Map<String, Object> filters = execution.filters();
        String window = windowLabel(filters);
        String meta = "数据来源：本店行为，统计时间：" + window + "（北京时间）" + scopeSuffix(filters);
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
                long maxCount = 0;
                for (Map<String, Object> r : rows) maxCount = Math.max(maxCount, ((Number) r.get("count")).longValue());
                List<String> winners = new ArrayList<>();
                for (Map<String, Object> r : rows) if (((Number) r.get("count")).longValue() == maxCount) {
                    String ck = String.valueOf(r.get("categoryKey"));
                    String nm = r.get("categoryName") != null ? String.valueOf(r.get("categoryName")) : categoryName(ck);
                    winners.add(nm + "（" + maxCount + " 次）");
                }
                String lead = winners.size() > 1 ? "并列第一：" + String.join("、", winners)
                        : "最多：" + String.join("、", winners);
                StringBuilder sb = new StringBuilder(meta + "，" + lead + "。全部类目：");
                for (int i = 0; i < rows.size(); i++) {
                    if (i > 0) sb.append("；");
                    Map<String, Object> r = rows.get(i);
                    String ck = String.valueOf(r.get("categoryKey"));
                    String nm = r.get("categoryName") != null ? String.valueOf(r.get("categoryName")) : categoryName(ck);
                    sb.append(nm).append("（").append(r.get("count")).append(" 次）");
                }
                yield sb.append("。").toString();
            }
            case "topProducts" -> {
                if (rows.isEmpty()) yield meta + " 内没有商品行为记录。";
                StringBuilder sb = new StringBuilder(meta + "，按行为次数排行（购买=下单商品行事件，非实售件数，实售请查询完成销量），前 " + rows.size() + "：");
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
                long tot = total instanceof Number ? ((Number) total).longValue() : 0;
                Object typeObj = filters.get("type");
                String label = typeObj == null ? "行为" : typeLabel(String.valueOf(typeObj));
                if (tot == 0) yield meta + "，统计时间内没有" + (typeObj == null ? "购物" : label) + "记录，无法计算高峰时段。";
                Object peak = filters.getOrDefault("peakHour", 0);
                Object peakCount = filters.getOrDefault("peakCount", 0);
                int h = peak instanceof Number ? ((Number) peak).intValue() : 0;
                @SuppressWarnings("unchecked")
                List<Integer> ph = (List<Integer>) filters.getOrDefault("peakHours", List.of());
                String hours;
                if (ph.size() > 1) {
                    StringBuilder hs = new StringBuilder();
                    for (int i = 0; i < ph.size(); i++) { if (i > 0) hs.append("、"); hs.append(String.format("%02d:00-%02d:00", ph.get(i), (ph.get(i) + 1) % 24)); }
                    hours = "并列高峰时段为 " + hs;
                } else {
                    hours = "高峰时段为 " + String.format("%02d:00-%02d:00", h, (h + 1) % 24);
                }
                yield meta + "，" + label + "合计 " + tot + " 次，" + hours + "（" + peakCount + " 次，完整 24 小时桶见明细）。";
            }
            default -> "已完成统计。";
        };
    }
}
