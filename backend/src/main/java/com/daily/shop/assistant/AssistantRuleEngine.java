package com.daily.shop.assistant;

import com.daily.shop.catalog.CategoryRow;
import com.daily.shop.catalog.ProductMapper;
import com.daily.shop.catalog.ProductRow;
import com.daily.shop.common.ApiException;
import com.daily.shop.common.TimeUtil;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** 规则模式问答执行器：只调用白名单六个只读工具，所有指标结果均来自数据库查询。 */
final class AssistantRuleEngine {
    private static final DateTimeFormatter MD = DateTimeFormatter.ofPattern("M 月 d 日");
    private static final ThreadLocal<Boolean> EXPLICIT_DATE = ThreadLocal.withInitial(() -> Boolean.FALSE);
    private final ProductMapper productMapper;
    private final AssistantToolService toolService;

    AssistantRuleEngine(ProductMapper productMapper, AssistantToolService toolService) {
        this.productMapper = productMapper;
        this.toolService = toolService;
    }

    Map<String, Object> query(String question, String ctxFrom, String ctxTo, String ctxType,
                              String ctxItem, String ctxCat, String ctxSubject, Integer ctxHour,
                              Map<String, Object> conv) {
        String q = question.trim();
        List<ProductRow> active = productMapper.findActive(null, null, null, null);
        List<CategoryRow> cats = productMapper.findCategories();
        if (ctxItem != null && !ctxItem.isBlank()) {
            for (ProductRow p : active) {
                if (String.valueOf(p.getId()).equals(ctxItem.trim()) && !containsName(q, p)) {
                    // page-selected product is fallback only; do not inject into text parsing
                }
            }
        }
        // ---- date range (Beijing natural day, half-open UTC) ----
        LocalDate today = fixedToday();
        LocalDate[] explicit = parseExplicitRange(q, today);
        LocalDate[] convDates = parseDateRangeFromContext(conv);
        boolean dateFollow = containsAny(q, "呢", "那", "差多少", "相差", "占全店", "卖了多少钱", "下单购买", "下单记录");
        if (convDates != null && conv != null && Boolean.TRUE.equals(conv.get("explicitDate")) && !dateFollow) convDates = null;
        LocalDate[] pageDates = parseDateRangeFromContext(ctxFrom, ctxTo);
        LocalDate[] chosen = explicit != null ? explicit
                : convDates != null ? convDates
                : pageDates != null ? pageDates
                : new LocalDate[]{today.minusDays(29), today};
        boolean explicitDate = explicit != null;
        EXPLICIT_DATE.set(explicitDate);
        LocalDateTime fromUtc = TimeUtil.beijingDayStartUtc(chosen[0]);
        LocalDateTime toUtc = TimeUtil.beijingDayStartUtc(chosen[1].plusDays(1));
        String fromStr = TimeUtil.formatUtc(fromUtc), toStr = TimeUtil.formatUtc(toUtc);
        String dateText = chosen[0].equals(chosen[1]) ? chosen[0].toString() : chosen[0] + " 至 " + chosen[1];

        // ---- products / unknown tokens / categories ----
        List<ProductRow> matched = findProductsInOrder(q, active);
        String unknown = extractUnknown(q, active, cats);
        List<ProductRow> convProducts = productsFromContext(conv, active);
        boolean ratio = q.contains("占全店") || q.contains("占比") || (q.contains("占") && q.contains("多少"));
        boolean whole = !ratio && containsAny(q, "全店", "所有商品", "全部商品", "所有分类", "全部分类", "整体", "整店", "全部类目");
        CategoryRow explicitCat = findCategoryInQuestion(q, cats);
        boolean currentCategory = containsAny(q, "当前分类", "本分类", "该分类", "这个分类", "当前类目", "该类目");
        boolean hasCategoryScope = explicitCat != null || currentCategory;
        String categoryKey = explicitCat != null ? String.valueOf(explicitCat.getId()) : null;
        if (currentCategory && categoryKey == null) {
            Object ck = conv == null ? null : conv.get("categoryKey");
            if (ck == null && ctxCat != null && !ctxCat.isBlank()) ck = ctxCat;
            if (ck != null) categoryKey = String.valueOf(ck);
        }
        boolean convHas = conv != null && !conv.isEmpty();
        String convType = convString(conv, "type");
        String convMetric = convString(conv, "metric");
        Object convCategoryObj = conv == null ? null : conv.get("categoryKey");
        Integer convHour = convInt(conv, "hour");
        String convSubject = convString(conv, "subjectKey");

        String type = detectType(q);
        boolean sortAsc = containsAny(q, "最低", "最少", "最小", "最差", "最便宜", "倒数");
        String sortDirection = sortAsc ? "asc" : "desc";
        boolean shishou = q.contains("实收");
        boolean explicitMetricWord = containsAny(q, "加购", "加入购物车", "购物车", "收藏", "浏览", "查看", "访问", "购买", "下单", "卖出", "售出", "销量", "销售额", "卖了多少", "多少钱", "金额", "多少人", "多少位", "几位", "人数", "差多少", "相差", "占全店", "占比", "高峰", "时段", "几点", "趋势", "每天", "哪天", "排行", "排名", "前三", "前3");
        boolean salesUnits = ((convMetric != null && convMetric.equals("salesUnits") && !explicitMetricWord && !containsAny(q, "加购", "加入购物车", "购物车", "收藏", "浏览", "查看", "访问", "购买", "下单", "人数", "多少人", "多少位", "销售额", "多少钱")) || containsAny(q, "实际卖出", "实际售出", "卖出多少件", "售出多少件", "卖了多少件", "销量", "实售", "实际销售多少件"));
        boolean salesAmount = (shishou && containsAny(q, "多少", "金额", "钱"))
                || (convMetric != null && convMetric.equals("salesAmount") && !explicitMetricWord && !containsAny(q, "加购", "加入购物车", "购物车", "收藏", "浏览", "查看", "访问", "购买", "下单", "人数", "多少人", "多少位", "销量", "多少件"))
                || containsAny(q, "销售额", "卖了多少钱", "销售金额")
                || (q.contains("卖") && (q.contains("多少钱") || q.contains("多少元") || q.contains("金额")));
        boolean behaviorBuy = (q.contains("下单") && containsAny(q, "几次", "几次记录", "多少条", "次数", "下单购买")) && !salesUnits && !salesAmount;
        boolean sales = salesUnits || salesAmount;
        boolean people = (("people".equals(convMetric) && !explicitMetricWord && type == null) || containsAny(q, "多少人", "多少位", "几位顾客", "几位", "有多少人", "多少人加购", "人数"));
        boolean diff = containsAny(q, "差多少", "相差", "多多少", "少多少", "谁更多", "哪个更多", "哪个多", "谁多", "比") || (q.contains("两个") && q.contains("差")) || (q.contains("谁") && containsAny(q, "多", "少", "高", "大"));
        boolean trendMax = containsAny(q, "哪天最多", "哪一天最多", "哪天最多", "哪一天最多", "哪天.*最多") || (containsAny(q, "哪天", "哪一天") && containsAny(q, "最多"));
        boolean trend = containsAny(q, "趋势", "每天", "每日", "逐日", "最近每天", "走势", "哪天", "哪一天") && !trendMax;
        boolean peak = containsAny(q, "几点", "几点钟", "时段", "高峰", "哪个小时");
        boolean rankingCategory = containsAny(q, "分类", "类目", "品类", "哪类");
        int topK = detectTopK(q);
        boolean ranking = !containsAny(q, "哪天", "哪一天", "时段", "几点", "几点钟")
                && (containsAny(q, "排行", "排名", "前三", "前3", "前二", "前2", "前五", "前5", "前几", "最受欢迎", "热门商品", "热门分类", "哪款商品", "哪个商品", "哪些商品", "卖得最好", "卖得最多", "买得最多", "购买最多", "加购最多", "浏览最多", "收藏最多")
                || (sales && containsAny(q, "最高", "最低", "最少", "最便宜", "第一", "最贵", "哪款", "哪个商品"))
                || ((q.contains("最多") || q.contains("最少")) && (q.contains("商品") || q.contains("款") || q.contains("分类") || q.contains("类目"))));
        boolean followupWord = containsAny(q, "呢", "那", "这", "相差", "占全店", "哪天", "几点", "差多少", "卖了多少钱", "下单购买", "下单记录");
        boolean askMetricClarify = false;

        // "独立问 洗衣液呢" without context/type/metric -> ask what metric
        boolean onlyNameFollowup = q.matches("^(那|这个|还有)?\\s*[\\p{IsHan}A-Za-z0-9]+\\s*(呢|怎么样|如何)?[？?]?$")
                && !matched.isEmpty() && type == null && !sales && !people && !ratio && !diff && !trend && !trendMax && !peak && !ranking && !behaviorBuy
                && convType == null && !convHas && (ctxType == null || ctxType.isBlank());
        if (onlyNameFollowup) {
            return result("请说明想看这款商品的哪个指标，例如浏览次数、收藏次数、加购次数、下单购买次数或实际售出件数。",
                    null, baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, null, null, null, null, null, "clarify"));
        }

        // inherit type for follow-ups ("收藏呢", "那洗衣液呢")
        if (type == null && !sales && !people && !ratio && !diff && !ranking && !trend && !trendMax && !peak) {
            if (convType != null) type = convType;
            else if (ctxType != null && !ctxType.isBlank()) type = ctxType;
        }
        if (type == null && (peak || ranking) && (q.contains("购买") || q.contains("下单"))) type = "buy";
        if (type == null && sales) type = "buy";
        if (type == null && containsAny(q, "加购")) type = "cart";
        if (type == null && containsAny(q, "收藏")) type = "fav";
        if (type == null && containsAny(q, "浏览", "查看", "访问")) type = "pv";
        if (type == null && containsAny(q, "购买", "下单")) type = "buy";

        // targets for follow-ups / comparison / context
        List<ProductRow> targets = new ArrayList<>();
        if (!whole && !hasCategoryScope) {
            if (!matched.isEmpty()) targets.addAll(matched);
            else if (!convProducts.isEmpty() && (followupWord || ratio || diff || trend || trendMax || peak || sales || people || behaviorBuy || convMetric != null)) targets.addAll(convProducts);
            else if (ctxItem != null && !ctxItem.isBlank() && unknown.isEmpty()) {
                for (ProductRow p : active) if (String.valueOf(p.getId()).equals(ctxItem.trim())) { targets.add(p); break; }
            }
        }
        List<ProductRow> compareTargets = new ArrayList<>(targets);
        if (diff && compareTargets.size() < 2) {
            for (ProductRow p : convProducts) if (!compareTargets.contains(p)) compareTargets.add(p);
        }
        // keep max two for comparison
        if (compareTargets.size() > 2) compareTargets = new ArrayList<>(compareTargets.subList(0, 2));

        // Unknown products: explicit unknown never replaced by page product or whole store
        if (!unknown.isEmpty() && matched.isEmpty()) {
            return result("本店未找到商品“" + unknown + "”，请确认商品名称后再查询（例如：抽纸、洗衣液、洗洁精）。",
                    null, baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, type, null, categoryKey, null, null, "unknown"));
        }
        if (matched.isEmpty() && unknown.isEmpty() && targets.isEmpty() && !whole && !hasCategoryScope && ctxItem != null && !ctxItem.isBlank() && !convHas && unknown.isEmpty()) {
            for (ProductRow p : active) if (String.valueOf(p.getId()).equals(ctxItem.trim())) { targets.add(p); break; }
        }
        String mixedNote = (!unknown.isEmpty() && !matched.isEmpty()) ? "另外，本店未找到商品“" + unknown + "”，请确认名称（没有用其他商品或全店替代）。" : "";

        // Build page filter base (date + hour default); whole store removes product/category/user; category scope removes product
        Integer hour = parseHour(q);
        boolean explicitHour = hour != null;
        if (hour == null && !whole) {
            if (convHas && convHour != null) hour = convHour;
            else if (ctxHour != null) hour = ctxHour;
        }
        if (whole) {
            Integer qh = parseHour(q);
            hour = qh != null ? qh : (convHour != null ? convHour : ctxHour);
        }
        String subject = whole ? null : (ctxSubject != null && !ctxSubject.isBlank() ? ctxSubject : convSubject);
        String category = whole ? null : (categoryKey != null ? categoryKey : (targets.isEmpty() && !hasCategoryScope ? (convCategoryObj != null ? String.valueOf(convCategoryObj) : (ctxCat != null && !ctxCat.isBlank() ? ctxCat : null)) : null));
        if (whole) category = null;
        if (currentCategory && categoryKey == null) {
            return result("当前没有选中的分类，请先在页面选择分类后再问“当前分类”。", null, baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, type, null, null, hour, subject, "clarify"));
        }

        boolean dayCompare = matched.size() < 2 && containsAny(q, "昨天", "昨日") && containsAny(q, "今天", "今日") && containsAny(q, "相差", "差多少", "多多少", "少多少");
        if (dayCompare) {
            return compareTwoDays(today, fromStr, toStr, type, convType, convMetric, salesUnits, salesAmount, people, behaviorBuy,
                    targets, category, hour, subject, whole, conv, cats);
        }
        // ask clarification if metric not specified for a generic count
        boolean numericIntent = sales || ratio || diff || trend || trendMax || peak || ranking || behaviorBuy || people || type != null;
        if (!numericIntent) {
            return result("请说明想看哪项统计：浏览次数、收藏次数、加购次数、下单购买次数，还是完成收款的销量/销售额？",
                    null, baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, null, null, category, hour, subject, "clarify"));
        }

        try {
            // ---------- Ranking ----------
            if (ranking) {
                if (rankingCategory) {
                    String rtype = type == null ? null : type;
                    Map<String, Object> args = new LinkedHashMap<>();
                    args.put("source", "LIVE"); args.put("from", fromStr); args.put("to", toStr);
                    args.put("topK", Math.max(1, Math.min(topK, 20)));
                    args.put("sortDirection", sortDirection);
                    if (rtype != null) args.put("type", rtype);
                    if (!whole) {
                        if (category != null) args.put("categoryKey", category);
                        if (subject != null) args.put("subjectKey", subject);
                        if (hour != null) args.put("hour", hour);
                    }
                    AssistantToolService.ToolExecution ex = toolService.execute("topCategories", args);
                    List<Map<String, Object>> rows = new ArrayList<>();
                    for (Map<String, Object> r : ex.rows()) {
                        Map<String, Object> row = new LinkedHashMap<>(r);
                        row.put("categoryName", r.get("categoryName") != null ? r.get("categoryName") : categoryName(String.valueOf(r.get("categoryKey")), cats));
                        rows.add(row);
                    }
                    String typeText = rtype == null ? "行为" : typeLabel(rtype);
                    StringBuilder sb = new StringBuilder(dateText + "（北京时间），" + (whole ? "全店" : "当前范围") + typeText + (sortAsc ? "最少的分类：" : "最多的分类：") + (rows.isEmpty() ? "暂无记录" : ""));
                    for (int i = 0; i < rows.size(); i++) {
                        if (i > 0) sb.append("、");
                        Map<String, Object> r = rows.get(i);
                        sb.append(i < topK ? (i + 1) + ". " : "").append(r.get("categoryName")).append(" ").append(r.get("count")).append(" 次");
                    }
                    sb.append("。").append(mixedNote);
                    return result(sb.toString(), "topCategories", ex.filters(), rows, ctx(conv, fromStr, toStr, rtype, null, category, hour, subject, "ranking"));
                }
                if (sales) {
                    Map<String, Object> args = new LinkedHashMap<>();
                    args.put("source", "LIVE"); args.put("from", fromStr); args.put("to", toStr);
                    args.put("ranking", true); args.put("topK", topK);
                    args.put("sortBy", salesAmount ? "salesAmount" : "soldUnits");
                    args.put("sortDirection", sortDirection);
                    if (!whole && category != null) args.put("categoryKey", category);
                    if (hour != null) args.put("hour", hour);
                    AssistantToolService.ToolExecution ex = toolService.execute("completedSales", args);
                    List<Map<String, Object>> rows = new ArrayList<>();
                    for (Map<String, Object> r : ex.rows()) {
                        Map<String, Object> row = new LinkedHashMap<>(r);
                        String pid = String.valueOf(r.get("productId"));
                        row.put("productName", productName(pid, active, cats));
                        rows.add(row);
                    }
                    String metricText = salesAmount ? "销售额" : "实售件数";
                    boolean singleTop = topK == 1 || (topK == 10 && containsAny(q, "最高", "最低", "第一", "最贵", "最便宜") && !containsAny(q, "前二", "前三", "前五", "前三名", "前3"));
                    StringBuilder sb = new StringBuilder(dateText + "（北京时间，按收款时间" + (hour != null ? "，" + String.format("%02d", hour) + " 时时段" : "") + "），" + (whole ? "全店" : (category != null ? categoryName(category, cats) + "范围" : "当前范围")));
                    if (rows.isEmpty()) sb.append("暂无完成收款记录。");
                    else if (singleTop) {
                        Map<String, Object> r = rows.get(0);
                        sb.append(metricText).append(sortAsc ? "最低的商品是" : "最高的商品是").append(r.get("productName")).append("，");
                        if (salesAmount) sb.append(money(r.get("salesAmount"))).append(" 元。");
                        else sb.append(r.get("soldUnits")).append(" 件。");
                    } else {
                        sb.append(metricText).append(sortAsc ? "最低排行前 " : "最高排行前 ").append(Math.min(topK, rows.size())).append("：");
                        for (int i = 0; i < rows.size(); i++) {
                            if (i > 0) sb.append("；");
                            Map<String, Object> r = rows.get(i);
                            sb.append(i + 1).append(". ").append(r.get("productName")).append(" ");
                            if (salesAmount) sb.append(money(r.get("salesAmount"))).append(" 元");
                            else sb.append(r.get("soldUnits")).append(" 件");
                        }
                        sb.append("。");
                    }
                    return result(sb.toString() + mixedNote, "completedSales", ex.filters(), rows, ctx(conv, fromStr, toStr, "buy", null, category, hour, null, salesAmount ? "salesRankingAmount" : "salesRankingUnits"));
                }
                String rtype = type == null ? "buy" : type;
                Map<String, Object> args = new LinkedHashMap<>();
                args.put("source", "LIVE"); args.put("from", fromStr); args.put("to", toStr);
                args.put("type", rtype); args.put("topK", topK);
                args.put("sortDirection", sortDirection);
                if (!whole && !hasCategoryScope) {
                    if (category != null) args.put("categoryKey", category);
                    if (subject != null) args.put("subjectKey", subject);
                    if (hour != null) args.put("hour", hour);
                } else if (!whole && category != null) args.put("categoryKey", category);
                AssistantToolService.ToolExecution ex = toolService.execute("topProducts", args);
                List<Map<String, Object>> rows = new ArrayList<>();
                List<ProductRow> ordered = new ArrayList<>();
                for (Map<String, Object> r : ex.rows()) {
                    Map<String, Object> row = new LinkedHashMap<>(r);
                    String pid = String.valueOf(r.get("itemKey"));
                    String name = productName(pid, active, cats);
                    row.put("productName", name);
                    rows.add(row);
                    for (ProductRow p : active) if (String.valueOf(p.getId()).equals(pid)) ordered.add(p);
                }
                String scope = whole ? "全店" : (category != null ? categoryName(category, cats) + "范围" : "当前范围");
                StringBuilder sb = new StringBuilder(dateText + "（北京时间），" + scope + " " + typeLabel(rtype) + (sortAsc ? "最少的前 " : "最多的前 ") + topK + " 款商品：");
                if (rows.isEmpty()) sb.append("暂无记录");
                for (int i = 0; i < rows.size(); i++) {
                    if (i > 0) sb.append("、");
                    Map<String, Object> r = rows.get(i);
                    sb.append(r.get("productName")).append(" ").append(r.get("count")).append(" 次");
                }
                sb.append("。").append(mixedNote);
                return result(sb.toString(), "topProducts", ex.filters(), rows, ctx(conv, fromStr, toStr, rtype, ordered, null, hour, null, "ranking"));
            }

            // ---------- Completed sales (valid settled_at, snapshot rows) ----------
            if (sales) {
                if (shishou && subject != null) {
                    return result("实收统计暂不支持按单个顾客筛选，请清除用户筛选后再查询，或使用店员实收页。", null, baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, "buy", targets, category, hour, null, "clarify"));
                }
                if (ratio) {
                    if (subject != null) {
                        return result("实收/销售额统计暂不支持按单个顾客筛选，请清除用户筛选后再查询。", null, baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, "buy", targets, category, hour, null, "clarify"));
                    }
                    if (targets.isEmpty() && !hasCategoryScope) {
                        return result("请先说明要计算占比的商品或分类，例如“抽纸销售额占全店多少？”。", null, baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, "buy", null, category, hour, null, "clarify"));
                    }
                    ProductRow rp = targets.size() == 1 ? targets.get(0) : null;
                    Map<String, Object> nargs = new LinkedHashMap<>();
                    nargs.put("source", "LIVE"); nargs.put("from", fromStr); nargs.put("to", toStr); nargs.put("ranking", false);
                    if (rp != null) nargs.put("itemKey", String.valueOf(rp.getId()));
                    if (!whole && category != null) nargs.put("categoryKey", category);
                    if (hour != null) nargs.put("hour", hour);
                    AssistantToolService.ToolExecution nex = toolService.execute("completedSales", nargs);
                    BigDecimal numAmt = BigDecimal.ZERO; long numUnits = 0;
                    for (Map<String, Object> r : nex.rows()) { numAmt = numAmt.add(dec(r.get("salesAmount"))); numUnits += num(r.get("soldUnits")); }
                    Map<String, Object> dargs = new LinkedHashMap<>();
                    dargs.put("source", "LIVE"); dargs.put("from", fromStr); dargs.put("to", toStr); dargs.put("ranking", false);
                    if (hour != null) dargs.put("hour", hour);
                    AssistantToolService.ToolExecution dex = toolService.execute("completedSales", dargs);
                    BigDecimal denAmt = BigDecimal.ZERO; long denUnits = 0;
                    for (Map<String, Object> r : dex.rows()) { denAmt = denAmt.add(dec(r.get("salesAmount"))); denUnits += num(r.get("soldUnits")); }
                    boolean byAmount = salesAmount;
                    String name = rp != null ? rp.getName() : (category != null ? categoryName(category, cats) + "合计" : "当前范围");
                    String hourText = hour != null ? "，" + String.format("%02d", hour) + " 点至 " + String.format("%02d", (hour + 1) % 24) + " 点" : "";
                    String ans;
                    if (byAmount) {
                        if (denAmt.compareTo(BigDecimal.ZERO) <= 0) ans = dateText + "（北京时间，按收款时间" + hourText + "），全店没有完成收款记录，无法计算销售额占比。";
                        else {
                            BigDecimal pct = numAmt.multiply(BigDecimal.valueOf(100)).divide(denAmt, 2, RoundingMode.HALF_UP);
                            ans = dateText + "（北京时间，按收款时间" + hourText + "），" + name + "销售额占全店的 " + pct.toPlainString() + "%（" + name + " " + money(numAmt) + " 元，全店 " + money(denAmt) + " 元）。";
                        }
                    } else {
                        if (denUnits <= 0) ans = dateText + "（北京时间，按收款时间" + hourText + "），全店没有完成收款记录，无法计算实售件数占比。";
                        else {
                            BigDecimal pct = BigDecimal.valueOf(numUnits).multiply(BigDecimal.valueOf(100)).divide(BigDecimal.valueOf(denUnits), 2, RoundingMode.HALF_UP);
                            ans = dateText + "（北京时间，按收款时间" + hourText + "），" + name + "实售件数占全店的 " + pct.toPlainString() + "%（" + name + " " + numUnits + " 件，全店 " + denUnits + " 件）。";
                        }
                    }
                    List<Map<String, Object>> rows = new ArrayList<>();
                    Map<String, Object> row = new LinkedHashMap<>();
                    row.put("productName", name); row.put("numerator", byAmount ? numAmt : numUnits); row.put("denominator", byAmount ? denAmt : denUnits);
                    row.put("salesAmount", numAmt); row.put("totalSalesAmount", denAmt); row.put("unit", byAmount ? "元" : "件"); rows.add(row);
                    return result(ans + mixedNote, "completedSales", dex.filters(), rows, ctx(conv, fromStr, toStr, "buy", targets, null, hour, null, "salesRatio"));
                }
                if (diff && compareTargets.size() >= 2) {
                    List<ProductRow> pair = new ArrayList<>(compareTargets.subList(0, 2));
                    BigDecimal a1 = BigDecimal.ZERO, a2 = BigDecimal.ZERO; long u1 = 0, u2 = 0;
                    for (int pi = 0; pi < 2; pi++) {
                        ProductRow pp = pair.get(pi);
                        Map<String, Object> cargs = new LinkedHashMap<>();
                        cargs.put("source", "LIVE"); cargs.put("from", fromStr); cargs.put("to", toStr); cargs.put("itemKey", String.valueOf(pp.getId())); cargs.put("ranking", false);
                        if (hour != null) cargs.put("hour", hour);
                        AssistantToolService.ToolExecution ex = toolService.execute("completedSales", cargs);
                        for (Map<String, Object> r : ex.rows()) {
                            if (pi == 0) { a1 = a1.add(dec(r.get("salesAmount"))); u1 += num(r.get("soldUnits")); }
                            else { a2 = a2.add(dec(r.get("salesAmount"))); u2 += num(r.get("soldUnits")); }
                        }
                    }
                    String ans;
                    if (salesAmount || !containsAny(q, "件", "销量", "数量")) {
                        if (a1.compareTo(a2) == 0) ans = dateText + "（北京时间，按收款时间），" + pair.get(0).getName() + "和" + pair.get(1).getName() + "销售额相同，均为 " + money(a1) + " 元。";
                        else if (a1.compareTo(a2) > 0) ans = dateText + "（北京时间，按收款时间），" + pair.get(0).getName() + "比" + pair.get(1).getName() + "销售额多 " + money(a1.subtract(a2)) + " 元（" + money(a1) + " 元对 " + money(a2) + " 元）。";
                        else ans = dateText + "（北京时间，按收款时间），" + pair.get(1).getName() + "比" + pair.get(0).getName() + "销售额多 " + money(a2.subtract(a1)) + " 元（" + money(a2) + " 元对 " + money(a1) + " 元）。";
                    } else {
                        if (u1 == u2) ans = dateText + "（北京时间，按收款时间），" + pair.get(0).getName() + "和" + pair.get(1).getName() + "实售件数相同，均为 " + u1 + " 件。";
                        else if (u1 > u2) ans = dateText + "（北京时间，按收款时间），" + pair.get(0).getName() + "比" + pair.get(1).getName() + "多实售 " + (u1 - u2) + " 件（" + u1 + " 件对 " + u2 + " 件）。";
                        else ans = dateText + "（北京时间，按收款时间），" + pair.get(1).getName() + "比" + pair.get(0).getName() + "多实售 " + (u2 - u1) + " 件（" + u2 + " 件对 " + u1 + " 件）。";
                    }
                    List<Map<String, Object>> srows = new ArrayList<>();
                    Map<String, Object> sr1 = new LinkedHashMap<>(); sr1.put("productName", pair.get(0).getName()); sr1.put("soldUnits", u1); sr1.put("salesAmount", a1); srows.add(sr1);
                    Map<String, Object> sr2 = new LinkedHashMap<>(); sr2.put("productName", pair.get(1).getName()); sr2.put("soldUnits", u2); sr2.put("salesAmount", a2); srows.add(sr2);
                    return result(ans + mixedNote, "completedSales", baseFilters(fromStr, toStr), srows,
                            ctx(conv, fromStr, toStr, "buy", pair, null, hour, null, "salesDiff"));
                }
                List<ProductRow> saleTargets = targets;
                List<Map<String, Object>> rows = new ArrayList<>();
                long totalUnits = 0; BigDecimal totalAmount = BigDecimal.ZERO;
                int totalLines = 0; long totalBuy = 0;
                String firstSql = null; List<Object> firstParams = null;
                Map<String, Object> lastFilters = null;
                if (saleTargets.isEmpty()) {
                    Map<String, Object> args = new LinkedHashMap<>();
                    args.put("source", "LIVE"); args.put("from", fromStr); args.put("to", toStr); args.put("ranking", false);
                    if (!whole && category != null) args.put("categoryKey", category);
                    if (hour != null) args.put("hour", hour);
                    AssistantToolService.ToolExecution ex = toolService.execute("completedSales", args);
                    firstSql = ex.sql(); firstParams = ex.params(); lastFilters = ex.filters();
                    for (Map<String, Object> r : ex.rows()) {
                        Map<String, Object> row = new LinkedHashMap<>(r);
                        row.put("productName", productName(String.valueOf(r.get("productId")), active, cats));
                        rows.add(row);
                        totalUnits += num(r.get("soldUnits")); totalAmount = totalAmount.add(dec(r.get("salesAmount")));
                        totalLines += (int) num(r.get("settledLines")); totalBuy += num(r.get("buyEvents"));
                    }
                    String scope = whole ? "全店" : (category != null ? categoryName(category, cats) + "范围" : (targets.isEmpty() ? "全店" : "本店"));
                    String hourText = hour != null ? "，" + String.format("%02d", hour) + " 点至 " + String.format("%02d", (hour + 1) % 24) + " 点" : "";
                    String timeTag = "（北京时间，按收款时间" + hourText + "）";
                    String unitWord = salesAmount ? (shishou ? "实收金额为 " + money(totalAmount) + " 元" : "销售额为 " + money(totalAmount) + " 元") : "实际售出 " + totalUnits + " 件" + (whole ? "，销售额 " + money(totalAmount) + " 元" : "");
                    String ans = dateText + timeTag + "，" + scope + (salesAmount ? "的" : "") + unitWord + "。";
                    if (!salesAmount && whole) ans = dateText + timeTag + "，全店" + unitWord + "。";
                    if (totalLines == 0) ans = dateText + timeTag + "，" + scope + "没有完成收款的记录。";
                    if (shishou) {
                        ans += " 说明：本结果复用店员实收同口径（仅统计已完成且已结算订单的实收金额）；受权限与范围限制，运营只读助手仅提供当前查询范围内的汇总，不展示店员逐笔实收明细、不能执行收款操作，逐笔明细请以店员实收页为准。";
                    }
                    return result(ans + mixedNote, "completedSales", lastFilters == null ? baseFilters(fromStr, toStr) : lastFilters, rows,
                            ctx(conv, fromStr, toStr, "buy", null, category, hour, null, salesAmount ? "salesAmount" : "salesUnits"));
                }
                for (ProductRow p : saleTargets) {
                    Map<String, Object> args = new LinkedHashMap<>();
                    args.put("source", "LIVE"); args.put("from", fromStr); args.put("to", toStr);
                    args.put("itemKey", String.valueOf(p.getId())); args.put("ranking", false);
                    if (hour != null) args.put("hour", hour);
                    if (category != null && !whole) args.put("categoryKey", category);
                    AssistantToolService.ToolExecution ex = toolService.execute("completedSales", args);
                    if (firstSql == null) { firstSql = ex.sql(); firstParams = ex.params(); lastFilters = ex.filters(); }
                    for (Map<String, Object> r : ex.rows()) {
                        Map<String, Object> row = new LinkedHashMap<>(r); row.put("productName", p.getName()); rows.add(row);
                        totalUnits += num(r.get("soldUnits")); totalAmount = totalAmount.add(dec(r.get("salesAmount")));
                        totalLines += (int) num(r.get("settledLines")); totalBuy += num(r.get("buyEvents"));
                    }
                }
                String hourTextP = hour != null ? "，" + String.format("%02d", hour) + " 点至 " + String.format("%02d", (hour + 1) % 24) + " 点" : "";
                StringBuilder sb = new StringBuilder(dateText + "（北京时间，按收款时间" + hourTextP + "），");
                if (saleTargets.size() == 1) {
                    ProductRow p = saleTargets.get(0);
                    if (totalLines == 0) sb.append(p.getName()).append("没有完成收款的记录。");
                    else if (salesAmount) sb.append(p.getName()).append(shishou ? "实收金额为 " : "销售额为 ").append(money(totalAmount)).append(" 元。");
                    else sb.append("有收款记录的订单共售出 ").append(totalUnits).append(" 件").append(p.getName()).append("。");
                } else {
                    for (int i = 0; i < saleTargets.size(); i++) {
                        if (i > 0) sb.append("；");
                        ProductRow p = saleTargets.get(i);
                        Map<String, Object> row = rows.size() > i ? rows.get(i) : Map.of();
                        if (salesAmount) sb.append(p.getName()).append("销售额 ").append(money(row.get("salesAmount"))).append(" 元");
                        else sb.append(p.getName()).append("实售 ").append(row.getOrDefault("soldUnits", 0)).append(" 件");
                    }
                    sb.append("。");
                }
                if (shishou) {
                    sb.append(" 说明：本结果复用店员实收同口径（仅统计已完成且已结算订单的实收金额）；受权限与范围限制，运营只读助手仅提供当前查询范围内的汇总，不展示店员逐笔实收明细、不能执行收款操作，逐笔明细请以店员实收页为准。");
                }
                return result(sb + mixedNote, "completedSales", lastFilters == null ? baseFilters(fromStr, toStr) : lastFilters, rows,
                        ctx(conv, fromStr, toStr, "buy", saleTargets, null, hour, null, salesAmount ? "salesAmount" : "salesUnits"));
            }

            // ---------- Ratio vs whole store ----------
            if (ratio) {
                List<ProductRow> ratioTargets = targets;
                if (ratioTargets.isEmpty() && hasCategoryScope) {
                    return result("请先说明要计算占比的商品，或直接问“纸品占全店多少”。", null,
                            baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, type, null, category, hour, null, "clarify"));
                }
                if (type == null) type = convType != null ? convType : "cart";
                Map<String, Object> numArgs = countArgs(fromStr, toStr, type, ratioTargets.size() == 1 ? ratioTargets.get(0) : null,
                        whole ? null : category, whole ? null : subject, hour, false);
                AssistantToolService.ToolExecution numEx = toolService.execute("countByType", numArgs);
                long num = countValue(numEx.rows(), type);
                Map<String, Object> denArgs = countArgs(fromStr, toStr, type, null, null, null, hour, false);
                AssistantToolService.ToolExecution denEx = toolService.execute("countByType", denArgs);
                long den = countValue(denEx.rows(), type);
                if (den <= 0) {
                    return result(dateText + "（北京时间），全店没有同口径记录，暂无可比较数据。", "countByType", denEx.filters(), List.of(),
                            ctx(conv, fromStr, toStr, type, ratioTargets, null, hour, null, "ratio"));
                }
                BigDecimal pct = BigDecimal.valueOf(num * 100.0 / den).setScale(2, RoundingMode.HALF_UP);
                String subjectName = ratioTargets.size() == 1 ? ratioTargets.get(0).getName()
                        : (hasCategoryScope && category != null ? categoryName(category, cats) : "当前范围");
                String ans = dateText + "（北京时间）" + (hour != null ? " " + String.format("%02d", hour) + " 时时段" : "")
                        + "，" + subjectName + "占全店" + typeLabel(type) + "的 " + pct.toPlainString() + "%，全店共 " + den
                        + " 次，其中" + subjectName + " " + num + " 次。";
                List<Map<String, Object>> rows = new ArrayList<>();
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("productName", subjectName); row.put("numerator", num); row.put("denominator", den); row.put("percentage", pct.doubleValue()); row.put("eventType", type);
                rows.add(row);
                return result(ans + mixedNote, "countByType", denEx.filters(), rows,
                        ctx(conv, fromStr, toStr, type, ratioTargets, category, hour, null, "ratio"));
            }

            // ---------- Difference / comparison ----------
            if (diff || (compareTargets.size() == 2 && matched.size() >= 2 && containsAny(q, "比", "差", "谁", "哪个"))) {
                if (compareTargets.size() < 2) {
                    return result("请说明要比较的两个商品，例如“抽纸和洗衣液差多少？”。", null,
                            baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, type, targets, category, hour, null, "clarify"));
                }
                List<ProductRow> pair = new ArrayList<>(compareTargets.subList(0, 2));
                if (sales) {
                    BigDecimal a1 = BigDecimal.ZERO, a2 = BigDecimal.ZERO; long u1 = 0, u2 = 0;
                    for (int pi = 0; pi < 2; pi++) {
                        ProductRow pp = pair.get(pi);
                        Map<String, Object> cargs = new LinkedHashMap<>();
                        cargs.put("source", "LIVE"); cargs.put("from", fromStr); cargs.put("to", toStr); cargs.put("itemKey", String.valueOf(pp.getId())); cargs.put("ranking", false);
                        if (hour != null) cargs.put("hour", hour);
                        AssistantToolService.ToolExecution ex = toolService.execute("completedSales", cargs);
                        for (Map<String, Object> r : ex.rows()) {
                            if (pi == 0) { a1 = a1.add(dec(r.get("salesAmount"))); u1 += num(r.get("soldUnits")); }
                            else { a2 = a2.add(dec(r.get("salesAmount"))); u2 += num(r.get("soldUnits")); }
                        }
                    }
                    String ans;
                    if (salesAmount) {
                        if (a1.compareTo(a2) == 0) ans = dateText + "（北京时间，按收款时间），" + pair.get(0).getName() + "和" + pair.get(1).getName() + "销售额相同，均为 " + money(a1) + " 元。";
                        else if (a1.compareTo(a2) > 0) ans = dateText + "（北京时间，按收款时间），" + pair.get(0).getName() + "比" + pair.get(1).getName() + "销售额多 " + money(a1.subtract(a2)) + " 元（" + money(a1) + " 元对 " + money(a2) + " 元）。";
                        else ans = dateText + "（北京时间，按收款时间），" + pair.get(1).getName() + "比" + pair.get(0).getName() + "销售额多 " + money(a2.subtract(a1)) + " 元（" + money(a2) + " 元对 " + money(a1) + " 元）。";
                    } else {
                        if (u1 == u2) ans = dateText + "（北京时间，按收款时间），" + pair.get(0).getName() + "和" + pair.get(1).getName() + "实售件数相同，均为 " + u1 + " 件。";
                        else if (u1 > u2) ans = dateText + "（北京时间，按收款时间），" + pair.get(0).getName() + "比" + pair.get(1).getName() + "多实售 " + (u1 - u2) + " 件（" + u1 + " 件对 " + u2 + " 件）。";
                        else ans = dateText + "（北京时间，按收款时间），" + pair.get(1).getName() + "比" + pair.get(0).getName() + "多实售 " + (u2 - u1) + " 件（" + u2 + " 件对 " + u1 + " 件）。";
                    }
                    List<Map<String, Object>> srows = new ArrayList<>();
                    Map<String, Object> sr1 = new LinkedHashMap<>(); sr1.put("productName", pair.get(0).getName()); sr1.put("soldUnits", u1); sr1.put("salesAmount", a1); srows.add(sr1);
                    Map<String, Object> sr2 = new LinkedHashMap<>(); sr2.put("productName", pair.get(1).getName()); sr2.put("soldUnits", u2); sr2.put("salesAmount", a2); srows.add(sr2);
                    return result(ans + mixedNote, "completedSales", baseFilters(fromStr, toStr), srows,
                            ctx(conv, fromStr, toStr, "buy", pair, null, hour, null, "salesDiff"));
                }
                if (type == null) type = convType != null ? convType : "cart";
                long c1 = queryProductCount(pair.get(0), fromStr, toStr, type, null, hour, false);
                long c2 = queryProductCount(pair.get(1), fromStr, toStr, type, null, hour, false);
                String ans;
                if (c1 == c2) ans = dateText + "（北京时间），" + pair.get(0).getName() + "和" + pair.get(1).getName() + typeLabel(type) + "一样多，均为 " + c1 + " 次。";
                else if (c1 > c2) ans = dateText + "（北京时间），" + pair.get(0).getName() + "比" + pair.get(1).getName() + "多" + typeLabel(type) + " " + (c1 - c2) + " 次（" + c1 + " 次对 " + c2 + " 次）。";
                else ans = dateText + "（北京时间），" + pair.get(1).getName() + "比" + pair.get(0).getName() + "多" + typeLabel(type) + " " + (c2 - c1) + " 次（" + c2 + " 次对 " + c1 + " 次）。";
                List<Map<String, Object>> rows = new ArrayList<>();
                rows.add(new LinkedHashMap<>(Map.of("productName", pair.get(0).getName(), "eventType", type, "count", c1)));
                rows.add(new LinkedHashMap<>(Map.of("productName", pair.get(1).getName(), "eventType", type, "count", c2)));
                return result(ans + mixedNote, "countByType", baseFilters(fromStr, toStr), rows,
                        ctx(conv, fromStr, toStr, type, pair, category, hour, null, "diff"));
            }

            // ---------- Trend max / trend ----------
            if (trendMax || trend) {
                List<ProductRow> trendTargets = targets;
                if (trendTargets.isEmpty() && !whole && !hasCategoryScope && convProducts.isEmpty() && ctxItem == null) {
                    return result("请说明要看哪款商品的每日趋势，或明确问“全店哪天加购最多”。", null,
                            baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, type, null, category, hour, null, "clarify"));
                }
                String ttype = type == null ? (convType != null ? convType : "cart") : type;
                if (trendMax && whole) {
                    Map<String, Object> args = new LinkedHashMap<>();
                    args.put("source", "LIVE"); args.put("from", fromStr); args.put("to", toStr); args.put("type", ttype);
                    if (hour != null) args.put("hour", hour);
                    AssistantToolService.ToolExecution ex = toolService.execute("trendByDay", args);
                    List<Map<String, Object>> rows = new ArrayList<>(ex.rows());
                    long max = 0; List<String> maxDays = new ArrayList<>();
                    for (Map<String, Object> r : rows) {
                        long c = num(r.get("count"));
                        if (c > max) { max = c; maxDays = new ArrayList<>(List.of(String.valueOf(r.get("date")))); }
                        else if (c == max && max > 0) maxDays.add(String.valueOf(r.get("date")));
                    }
                    String ans = max == 0 ? dateText + "（北京时间），全店没有" + typeLabel(ttype) + "记录。"
                            : dateText + "（北京时间），全店" + (maxDays.size() > 1 ? "在 " + joinChineseDates(maxDays) + " 并列最多，均为 " : "在 " + cnDate(maxDays.get(0)) + " 最多，共 ") + max + " 次" + (maxDays.size() > 1 ? "。" : "。");
                    return result(ans, "trendByDay", ex.filters(), rows, ctx(conv, fromStr, toStr, ttype, null, null, hour, null, "trendMax"));
                }
                List<ProductRow> tlist = trendTargets.isEmpty() ? List.of() : trendTargets;
                if (tlist.isEmpty()) {
                    // category / current range trend max
                    Map<String, Object> args = new LinkedHashMap<>();
                    args.put("source", "LIVE"); args.put("from", fromStr); args.put("to", toStr); args.put("type", ttype);
                    if (category != null) args.put("categoryKey", category);
                    if (hour != null) args.put("hour", hour);
                    AssistantToolService.ToolExecution ex = toolService.execute("trendByDay", args);
                    List<Map<String, Object>> rows = new ArrayList<>(ex.rows());
                    long max = 0; List<String> maxDays = new ArrayList<>();
                    for (Map<String, Object> r : rows) {
                        long c = num(r.get("count"));
                        if (c > max) { max = c; maxDays = new ArrayList<>(List.of(String.valueOf(r.get("date")))); }
                        else if (c == max && max > 0) maxDays.add(String.valueOf(r.get("date")));
                    }
                    String scope = whole ? "全店" : (category != null ? categoryName(category, cats) + "合计" : "当前范围");
                    String ans = max == 0 ? dateText + "（北京时间），" + scope + "没有" + typeLabel(ttype) + "记录。"
                            : dateText + "（北京时间），" + scope + "在 " + (maxDays.size() > 1 ? joinChineseDates(maxDays) + " 并列最多" : cnDate(maxDays.get(0)) + " 最多") + "，" + (maxDays.size() > 1 ? "均为 " : "共 ") + max + " 次。";
                    return result(ans, "trendByDay", ex.filters(), rows, ctx(conv, fromStr, toStr, ttype, null, category, hour, null, "trendMax"));
                }
                List<Map<String, Object>> allRows = new ArrayList<>();
                Map<String, Long> totals = new LinkedHashMap<>();
                Map<String, String> maxDay = new LinkedHashMap<>();
                Map<String, Long> maxVal = new LinkedHashMap<>();
                Map<String, Object> lastFilters = null;
                for (ProductRow p : tlist) {
                    Map<String, Object> args = countArgs(fromStr, toStr, ttype, p, null, null, hour, false);
                    args.remove("type"); args.put("type", ttype);
                    AssistantToolService.ToolExecution ex = toolService.execute("trendByDay", args);
                    lastFilters = ex.filters();
                    long total = 0;
                    for (Map<String, Object> r : ex.rows()) {
                        Map<String, Object> row = new LinkedHashMap<>(r);
                        row.put("productName", p.getName());
                        allRows.add(row);
                        if (Objects.equals(String.valueOf(r.get("eventType")), ttype)) {
                            long c = num(r.get("count")); total += c;
                            String d = String.valueOf(r.get("date"));
                            if (c > maxVal.getOrDefault(p.getName(), 0L)) { maxVal.put(p.getName(), c); maxDay.put(p.getName(), d); }
                        }
                    }
                    totals.put(p.getName(), total);
                }
                if (trendMax) {
                    StringBuilder sb = new StringBuilder(dateText + "（北京时间），");
                    for (int i = 0; i < tlist.size(); i++) {
                        if (i > 0) sb.append("；");
                        ProductRow p = tlist.get(i);
                        long mv = maxVal.getOrDefault(p.getName(), 0L);
                        if (mv == 0) sb.append(p.getName()).append("没有").append(typeLabel(ttype)).append("记录");
                        else sb.append(p.getName()).append("在 ").append(cnDate(maxDay.get(p.getName()))).append(" ").append(typeLabel(ttype)).append("最多，共 ").append(mv).append(" 次");
                    }
                    return result(sb.append("。").append(mixedNote).toString(), "trendByDay", lastFilters, allRows,
                            ctx(conv, fromStr, toStr, ttype, tlist, null, hour, null, "trendMax"));
                }
                StringBuilder sb = new StringBuilder(dateText + "（北京时间），");
                for (int i = 0; i < tlist.size(); i++) {
                    if (i > 0) sb.append("；");
                    ProductRow p = tlist.get(i);
                    sb.append(p.getName()).append(typeLabel(ttype)).append("共 ").append(totals.getOrDefault(p.getName(), 0L)).append(" 次");
                }
                sb.append("，逐日明细见下方分组。").append(mixedNote);
                // filter to requested type for clarity
                return result(sb.toString(), "trendByDay", lastFilters, allRows,
                        ctx(conv, fromStr, toStr, ttype, tlist, null, hour, null, "trend"));
            }

            // ---------- Purchase peaks ----------
            if (peak) {
                String ptype = type == null ? (convType != null ? convType : "buy") : type;
                List<ProductRow> peakTargets = targets;
                Integer peakHour = parseHour(q);
                List<Map<String, Object>> rows = new ArrayList<>();
                if (peakTargets.isEmpty()) {
                    Map<String, Object> args = new LinkedHashMap<>();
                    args.put("source", "LIVE"); args.put("from", fromStr); args.put("to", toStr); args.put("type", ptype);
                    if (!whole) {
                        if (category != null) args.put("categoryKey", category);
                        if (subject != null) args.put("subjectKey", subject);
                    }
                    AssistantToolService.ToolExecution ex = toolService.execute("purchasePeaks", args);
                    List<Map<String, Object>> r24 = ex.rows();
                    long total = r24.stream().mapToLong(r -> num(r.get("count"))).sum();
                    String scope = whole ? "全店" : (category != null ? categoryName(category, cats) + "合计" : (subject == null ? "全店" : "当前范围"));
                    if (total == 0) {
                        return result(dateText + "（北京时间），" + scope + "没有" + typeLabel(ptype) + "记录，无法计算高峰时段。",
                                "purchasePeaks", ex.filters(), List.of(), ctx(conv, fromStr, toStr, ptype, null, category, null, subject, "peak"));
                    }
                    for (Map<String, Object> r : r24) if (num(r.get("count")) > 0) rows.add(new LinkedHashMap<>(r));
                    long max = r24.stream().mapToLong(r -> num(r.get("count"))).max().orElse(0);
                    List<Integer> hours = new ArrayList<>();
                    for (Map<String, Object> r : r24) if (num(r.get("count")) == max) hours.add(((Number) r.get("hour")).intValue());
                    String hs = joinHours(hours);
                    String ans = dateText + "（北京时间），" + scope + typeLabel(ptype) + "高峰在 " + hs + (hours.size() > 1 ? " 并列最高" : " 最高") + "，累计 " + max + " 次。";
                    return result(ans, "purchasePeaks", ex.filters(), rows, ctx(conv, fromStr, toStr, ptype, null, category, null, subject, "peak"));
                }
                StringBuilder sb = new StringBuilder(dateText + "（北京时间），");
                long lastMax = 0; String lastHours = ""; List<ProductRow> peakRowsProducts = new ArrayList<>();
                for (int i = 0; i < peakTargets.size(); i++) {
                    ProductRow p = peakTargets.get(i);
                    Map<String, Object> args = new LinkedHashMap<>();
                    args.put("source", "LIVE"); args.put("from", fromStr); args.put("to", toStr); args.put("type", ptype); args.put("itemKey", String.valueOf(p.getId()));
                    AssistantToolService.ToolExecution ex = toolService.execute("purchasePeaks", args);
                    List<Map<String, Object>> r24 = ex.rows();
                    long total = r24.stream().mapToLong(r -> num(r.get("count"))).sum();
                    if (i > 0) sb.append("；");
                    if (total == 0) { sb.append(p.getName()).append("没有").append(typeLabel(ptype)).append("记录"); continue; }
                    long max = r24.stream().mapToLong(r -> num(r.get("count"))).max().orElse(0);
                    List<Integer> hours = new ArrayList<>();
                    for (Map<String, Object> r : r24) if (num(r.get("count")) == max) hours.add(((Number) r.get("hour")).intValue());
                    sb.append(p.getName()).append(typeLabel(ptype)).append("高峰在 ").append(joinHours(hours)).append("，累计 ").append(max).append(" 次");
                    lastMax = max; lastHours = joinHours(hours); peakRowsProducts.add(p);
                    for (Map<String, Object> r : r24) if (num(r.get("count")) > 0) {
                        Map<String, Object> row = new LinkedHashMap<>(r); row.put("productName", p.getName()); rows.add(row);
                    }
                }
                return result(sb.append("。").append(mixedNote).toString(), "purchasePeaks", baseFilters(fromStr, toStr), rows,
                        ctx(conv, fromStr, toStr, ptype, peakTargets, null, null, null, "peak"));
            }

            // ---------- Count / distinct people ----------
            List<ProductRow> countTargets = targets;
            if (type == null) {
                if (behaviorBuy) type = "buy";
                else if (people) type = convType != null ? convType : null;
                else if (countTargets.isEmpty() && !whole && !hasCategoryScope && convType != null) type = convType;
            }
            if (type == null && people) {
                return result("请说明是哪种行为的人数，例如“多少人加购过抽纸”或“多少人购买过洗衣液”。", null,
                        baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, null, countTargets, category, hour, subject, "clarify"));
            }
            if (type == null) {
                return result("请说明想看哪种行为：浏览、收藏、加购还是购买？", null,
                        baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, null, countTargets, category, hour, subject, "clarify"));
            }
            boolean distinct = people;
            boolean effectiveWhole = whole;
            boolean effectiveCategory = hasCategoryScope && countTargets.isEmpty() && !whole;
            if (countTargets.isEmpty()) {
                Map<String, Object> args = countArgs(fromStr, toStr, type, null,
                        effectiveWhole ? null : category, effectiveWhole ? null : subject, hour, distinct);
                AssistantToolService.ToolExecution ex = toolService.execute("countByType", args);
                long count = countValue(ex.rows(), type);
                String scope = effectiveWhole ? "全店" : (effectiveCategory && category != null ? categoryName(category, cats) + "合计" : "当前范围");
                String ans;
                String timeTag = "（北京时间" + (hour != null ? "，" + String.format("%02d", hour) + " 时时段" : "") + "）";
                if (distinct) ans = dateText + timeTag + "，" + scope + "共有 " + count + " 位顾客" + typeVerb(type) + "过商品。";
                else if (effectiveCategory && category != null) ans = dateText + timeTag + "，" + categoryName(category, cats) + "合计" + typeLabel(type) + " " + count + " 次。";
                else if (effectiveWhole) ans = dateText + timeTag + "，全店共" + typeLabel(type) + " " + count + " 次。";
                else ans = dateText + timeTag + "，当前范围" + typeLabel(type) + " " + count + " 次。";
                return result(ans + mixedNote, "countByType", ex.filters(), ex.rows(),
                        ctx(conv, fromStr, toStr, type, null, effectiveWhole ? null : category, hour, effectiveWhole ? null : subject, distinct ? "people" : "count"));
            }
            List<Map<String, Object>> rows = new ArrayList<>();
            List<String> parts = new ArrayList<>();
            Map<String, Object> lastFilters = null;
            for (ProductRow p : countTargets) {
                Map<String, Object> args = countArgs(fromStr, toStr, type, p, null, null, hour, distinct);
                AssistantToolService.ToolExecution ex = toolService.execute("countByType", args);
                lastFilters = ex.filters();
                long count = countValue(ex.rows(), type);
                if (distinct) {
                    Map<String, Object> row = new LinkedHashMap<>();
                    row.put("productName", p.getName()); row.put("eventType", type); row.put("count", count); row.put("unit", "人");
                    rows.add(row);
                    parts.add("共有 " + count + " 位顾客" + typeVerb(type) + "过" + p.getName());
                } else {
                    Map<String, Object> row = new LinkedHashMap<>();
                    row.put("productName", p.getName()); row.put("eventType", type); row.put("count", count);
                    rows.add(row);
                    parts.add(p.getName() + typeLabel(type) + " " + count + " 次");
                }
            }
            String prefix = dateText + "（北京时间" + (hour != null ? "，" + String.format("%02d", hour) + " 时时段" : "") + "），";
            String ans;
            if (parts.size() == 1) {
                ProductRow p = countTargets.get(0);
                if (distinct) ans = prefix + "共有 " + rows.get(0).get("count") + " 位顾客" + typeVerb(type) + "过" + p.getName() + "。";
                else ans = prefix + p.getName() + typeLabel(type) + " " + rows.get(0).get("count") + " 次。";
            } else ans = prefix + String.join("；", parts) + "。";
            return result(ans + mixedNote, "countByType", lastFilters == null ? baseFilters(fromStr, toStr) : lastFilters, rows,
                    ctx(conv, fromStr, toStr, type, countTargets, null, hour, null, distinct ? "people" : "count"));
        } catch (ApiException ex) {
            return result("查询条件暂不支持：" + ex.getMessage(), null, baseFilters(fromStr, toStr), List.of(),
                    ctx(conv, fromStr, toStr, type, targets, category, hour, subject, "clarify"));
        }
    }

    private Map<String, Object> compareTwoDays(LocalDate today, String fromStr, String toStr, String type, String convType,
                                               String convMetric, boolean salesUnits, boolean salesAmount, boolean people,
                                               boolean behaviorBuy, List<ProductRow> targets, String category,
                                               Integer hour, String subject, boolean whole, Map<String, Object> conv,
                                               List<CategoryRow> cats) {
        String metric = salesAmount || "salesAmount".equals(convMetric) ? "salesAmount"
                : salesUnits || "salesUnits".equals(convMetric) ? "salesUnits"
                : people || "people".equals(convMetric) ? "people" : null;
        if (metric == null) {
            String t = type != null ? type : convType;
            if (t == null) {
                return result("请说明要比较哪个指标，例如加购次数、实收金额、销售额、实售件数或去重人数。", null,
                        baseFilters(fromStr, toStr), List.of(), ctx(conv, fromStr, toStr, null, targets, category, hour, subject, "clarify"));
            }
            metric = "count:" + t;
        }
        ProductRow product = targets.size() == 1 ? targets.get(0) : null;
        LocalDate yesterday = today.minusDays(1);
        LocalDate[] dates = {yesterday, today};
        long[] values = new long[2]; BigDecimal[] amounts = {BigDecimal.ZERO, BigDecimal.ZERO}; long[] units = {0, 0};
        List<Map<String, Object>> rows = new ArrayList<>();
        Map<String, Object> lastFilters = null;
        for (int i = 0; i < 2; i++) {
            LocalDateTime f = TimeUtil.beijingDayStartUtc(dates[i]), t = TimeUtil.beijingDayStartUtc(dates[i].plusDays(1));
            String fstr = TimeUtil.formatUtc(f), tstr = TimeUtil.formatUtc(t);
            Map<String, Object> args = new LinkedHashMap<>();
            args.put("source", "LIVE"); args.put("from", fstr); args.put("to", tstr);
            if (metric.startsWith("count:")) {
                args.put("type", metric.substring(6));
                if (product != null) args.put("itemKey", String.valueOf(product.getId()));
                if (!whole && category != null) args.put("categoryKey", category);
                if (hour != null) args.put("hour", hour);
                if (whole) { args.remove("categoryKey"); args.remove("subjectKey"); }
                else if (subject != null) args.put("subjectKey", subject);
                AssistantToolService.ToolExecution ex = toolService.execute("countByType", args);
                lastFilters = ex.filters();
                values[i] = countValue(ex.rows(), metric.substring(6));
            } else if ("people".equals(metric)) {
                String ptype = type != null ? type : (convType != null ? convType : "cart");
                args.put("type", ptype); args.put("distinctSubject", true);
                if (product != null) args.put("itemKey", String.valueOf(product.getId()));
                if (!whole && category != null) args.put("categoryKey", category);
                if (hour != null) args.put("hour", hour);
                if (whole) { args.remove("categoryKey"); args.remove("subjectKey"); }
                else if (subject != null) args.put("subjectKey", subject);
                AssistantToolService.ToolExecution ex = toolService.execute("countByType", args);
                lastFilters = ex.filters(); values[i] = countValue(ex.rows(), ptype);
            } else {
                args.put("ranking", false);
                if (product != null) args.put("itemKey", String.valueOf(product.getId()));
                if (!whole && category != null) args.put("categoryKey", category);
                if (hour != null) args.put("hour", hour);
                AssistantToolService.ToolExecution ex = toolService.execute("completedSales", args);
                lastFilters = ex.filters();
                for (Map<String, Object> r : ex.rows()) { amounts[i] = amounts[i].add(dec(r.get("salesAmount"))); units[i] += num(r.get("soldUnits")); }
                values[i] = "salesAmount".equals(metric) ? 0 : units[i];
            }
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("date", dates[i].toString()); row.put("value", "salesAmount".equals(metric) ? amounts[i] : values[i]);
            rows.add(row);
        }
        String scope = product != null ? product.getName() : (whole ? "全店" : (category != null ? categoryName(category, cats) + "合计" : "全店"));
        String hourText = hour != null ? "，" + String.format("%02d", hour) + " 点至 " + String.format("%02d", (hour + 1) % 24) + " 点" : "";
        String unit = "salesAmount".equals(metric) ? " 元" : "salesUnits".equals(metric) ? " 件" : "people".equals(metric) ? " 人" : " 次";
        String label = "salesAmount".equals(metric) ? "销售额" : "salesUnits".equals(metric) ? "实售件数" : "people".equals(metric) ? "去重人数" : typeLabel(metric.substring(6)) + "次数";
        String prefix = yesterday + "（昨天）与 " + today + "（今天），" + scope + label;
        if ("salesAmount".equals(metric)) {
            BigDecimal d = amounts[1].subtract(amounts[0]);
            String cmp = d.signum() == 0 ? "相同" : d.signum() > 0 ? "今天比昨天多 " + money(d) + " 元" : "今天比昨天少 " + money(d.abs()) + " 元";
            return result(prefix + "（按收款时间" + hourText + "）：昨天 " + money(amounts[0]) + " 元，今天 " + money(amounts[1]) + " 元，" + cmp + "。",
                    "completedSales", lastFilters == null ? baseFilters(fromStr, toStr) : lastFilters, rows,
                    ctx(conv, TimeUtil.formatUtc(TimeUtil.beijingDayStartUtc(today)), TimeUtil.formatUtc(TimeUtil.beijingDayStartUtc(today.plusDays(1))), "buy", product == null ? null : List.of(product), category, hour, subject, "salesAmount"));
        }
        long v0 = values[0], v1 = values[1];
        long diff = v1 - v0;
        String cmp = diff == 0 ? "相同" : diff > 0 ? "今天比昨天多 " + diff + unit : "今天比昨天少 " + (-diff) + unit;
        return result(prefix + (hour != null ? "（" + String.format("%02d", hour) + " 点至 " + String.format("%02d", (hour + 1) % 24) + " 点）" : "") + "：昨天 " + v0 + unit + "，今天 " + v1 + unit + "，" + cmp + "。",
                "completedSales", lastFilters == null ? baseFilters(fromStr, toStr) : lastFilters, rows,
                ctx(conv, TimeUtil.formatUtc(TimeUtil.beijingDayStartUtc(today)), TimeUtil.formatUtc(TimeUtil.beijingDayStartUtc(today.plusDays(1))), metric.startsWith("count:") ? metric.substring(6) : "buy", product == null ? null : List.of(product), category, hour, subject, metric));
    }

    private long queryProductCount(ProductRow p, String from, String to, String type, String category, Integer hour, boolean distinct) {
        AssistantToolService.ToolExecution ex = toolService.execute("countByType",
                countArgs(from, to, type, p, category, null, hour, distinct));
        return countValue(ex.rows(), type);
    }

    private Map<String, Object> countArgs(String from, String to, String type, ProductRow p, String category,
                                          String subject, Integer hour, boolean distinct) {
        Map<String, Object> args = new LinkedHashMap<>();
        args.put("source", "LIVE"); args.put("from", from); args.put("to", to);
        if (type != null) args.put("type", type);
        if (p != null) args.put("itemKey", String.valueOf(p.getId()));
        if (category != null) args.put("categoryKey", category);
        if (subject != null) args.put("subjectKey", subject);
        if (hour != null) args.put("hour", hour);
        if (distinct) args.put("distinctSubject", true);
        return args;
    }

    private static long countValue(List<Map<String, Object>> rows, String type) {
        long sum = 0;
        for (Map<String, Object> r : rows) {
            if (type == null || type.equals(String.valueOf(r.get("eventType")))) sum += num(r.get("count"));
        }
        return sum;
    }

    private static long num(Object o) { return o instanceof Number ? ((Number) o).longValue() : 0L; }
    private static BigDecimal dec(Object o) { return o == null ? BigDecimal.ZERO : new BigDecimal(String.valueOf(o)); }
    private static String money(Object o) { return dec(o).setScale(2, RoundingMode.HALF_UP).toPlainString(); }

    private static String typeLabel(String t) {
        return switch (t == null ? "" : t) { case "pv" -> "浏览"; case "fav" -> "收藏"; case "cart" -> "加购"; case "buy" -> "购买"; default -> "行为"; };
    }
    private static String typeVerb(String t) {
        return switch (t == null ? "" : t) { case "pv" -> "浏览"; case "fav" -> "收藏"; case "cart" -> "加购"; case "buy" -> "购买（下单）"; default -> "操作"; };
    }
    private static String detectType(String q) {
        if (containsAny(q, "加购", "加入购物车", "购物车")) return "cart";
        if (containsAny(q, "收藏")) return "fav";
        if (containsAny(q, "浏览", "查看", "访问")) return "pv";
        if (containsAny(q, "购买", "下单", "买过")) return "buy";
        return null;
    }
    private static boolean containsName(String q, ProductRow p) { return p.getName() != null && q.contains(p.getName()); }
    private static boolean containsAny(String q, String... words) { for (String w : words) if (q.contains(w)) return true; return false; }

    static List<ProductRow> findProductsInOrder(String q, List<ProductRow> active) {
        List<int[]> hits = new ArrayList<>();
        List<ProductRow> rows = new ArrayList<>();
        List<ProductRow> sorted = new ArrayList<>(active);
        sorted.sort(Comparator.comparingInt((ProductRow p) -> p.getName() == null ? 0 : p.getName().length()).reversed());
        String masked = q;
        for (ProductRow p : sorted) {
            if (p.getName() == null || p.getName().isBlank()) continue;
            int idx = q.indexOf(p.getName());
            if (idx >= 0) {
                hits.add(new int[]{idx, rows.size()});
                rows.add(p);
                masked = masked.replace(p.getName(), " ");
            }
        }
        List<ProductRow> ordered = new ArrayList<>();
        hits.sort(Comparator.comparingInt(a -> a[0]));
        for (int[] h : hits) ordered.add(rows.get(h[1]));
        return ordered;
    }

    private static CategoryRow findCategoryInQuestion(String q, List<CategoryRow> cats) {
        for (CategoryRow c : cats) if (c.getName() != null && !c.getName().isBlank() && q.contains(c.getName())) return c;
        return null;
    }

    static String extractUnknown(String q, List<ProductRow> active, List<CategoryRow> cats) {
        String rest = q;
        List<ProductRow> sorted = new ArrayList<>(active);
        sorted.sort(Comparator.comparingInt((ProductRow p) -> p.getName() == null ? 0 : p.getName().length()).reversed());
        for (ProductRow p : sorted) if (p.getName() != null) rest = rest.replace(p.getName(), " ");
        for (CategoryRow c : cats) if (c.getName() != null) rest = rest.replace(c.getName(), " ");
        rest = rest.replaceAll("\\d{4}\\s*年\\s*\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日", " ")
                .replaceAll("\\d{4}-\\d{1,2}-\\d{1,2}", " ").replaceAll("\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日", " ")
                .replaceAll("\\d{1,2}\\s*[点时]\\s*(?:到|至|-|~)?\\s*\\d{0,2}\\s*[点时]?", " ");
        String[] stop = {"今天","昨天","前天","近7天","近七天","最近7天","最近七天","过去7天","近30天","最近30天","近一个月","最近一个月","这段时间","这七天","七天","30天","页面","显示","日期","统计","时间","期间","本店","全店","所有商品","全部商品","所有分类","全部分类","整体","整店","全部类目","当前分类","本分类","该分类","这个分类","当前类目","该类目","所有","全部","哪些","哪个","哪款商品","哪个商品","哪个分类","哪个时段","哪天","哪一天","什么时候","是什么","什么","如何","怎么样","怎么","多少","多少次","多少位","多少人","几位","几次","几号","几点钟","几点","时段","高峰","最高","最多","最少","多多少","少多少","差多少","相差","占全店","占比","占","比","分别","一共","合计","总计","共","排","排行","排名","前三名","前三","前3名","前3","前二","前2","前五","前5","前几","三款","三个","两款","两个","一款","一个","款","种","个","名","位","商品","产品","分类","类目","品类","加购","加入购物车","购物车","收藏","浏览","查看","访问","购买","下单","买过","卖出","售出","卖了","卖掉","实际","销量","销售额","销售金额","销售额","成交额","成交","金额","多少钱","元","件","人","顾客","记录","次数","呢","吗","的","了","在","的","和","与","跟","及","以及","还有","那","这","个","一起","分别","同样","同","期","每","每天","每日","趋势","走势","逐日","最近","每天情况"};
        List<String> stops = new ArrayList<>(java.util.Arrays.asList(stop));
        stops.addAll(List.of("同一小时","这个时段","该时段","这时段","小时","钟头","次数","几次","一次","两次","三次","多少回","回","该商品","这款商品","这款","此商品","它","被","把","请问","请","看看","查一下","一下","分别","各自","比较","相比","对比","现在","目前","当前","谁","过","取消","几笔","退款","卖得最好","卖得最多","谁得更多","谁更多","得更多","更多","得","是谁","是哪","有过","实收","收款","收入","订单","笔数","转化率","比例","最高","最低","第一","什么","如何","怎么","是否","为什么","哪里","哪些","哪类","几时","明天","全部","所有","店铺","销售","金额","卖了多少","卖了","顾客","用户","位","件","元","第","这","那","吗","呢","还","还有","有","是","帮","对比","相差","差","多","少","更","最"));
        stops.sort(Comparator.comparingInt(String::length).reversed());
        for (String w : stops) rest = rest.replace(w, " ");
        rest = rest.replaceAll("[\\p{Punct}\\s，。？！、；：（）()【】\\[\\]“”\"'0-9]+", "");
        return rest.length() >= 2 ? rest : "";
    }

    private static LocalDate[] parseExplicitRange(String q, LocalDate today) {
        if (containsAny(q, "今天", "今日")) return new LocalDate[]{today, today};
        if (containsAny(q, "昨天", "昨日")) return new LocalDate[]{today.minusDays(1), today.minusDays(1)};
        if (containsAny(q, "近7天", "近七天", "最近7天", "最近七天", "过去7天", "近一周", "最近一周")) return new LocalDate[]{today.minusDays(6), today};
        if (containsAny(q, "近30天", "最近30天", "近一个月", "最近一个月", "过去30天")) return new LocalDate[]{today.minusDays(29), today};
        Pattern full = Pattern.compile("(\\d{4})\\s*年\\s*(\\d{1,2})\\s*月\\s*(\\d{1,2})\\s*日");
        Matcher m = full.matcher(q);
        if (m.find()) {
            LocalDate start = safeDate(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)), Integer.parseInt(m.group(3)));
            if (start == null) return null;
            LocalDate end = start;
            if (m.find()) { LocalDate e = safeDate(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)), Integer.parseInt(m.group(3))); if (e != null && !e.isBefore(start)) end = e; }
            return new LocalDate[]{start, end};
        }
        Pattern iso = Pattern.compile("(\\d{4})-(\\d{1,2})-(\\d{1,2})");
        m = iso.matcher(q);
        if (m.find()) {
            LocalDate start = safeDate(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)), Integer.parseInt(m.group(3)));
            if (start == null) return null;
            LocalDate end = start;
            if (m.find()) { LocalDate e = safeDate(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)), Integer.parseInt(m.group(3))); if (e != null && !e.isBefore(start)) end = e; }
            return new LocalDate[]{start, end};
        }
        Pattern md = Pattern.compile("(\\d{1,2})\\s*月\\s*(\\d{1,2})\\s*日");
        m = md.matcher(q);
        if (m.find()) {
            LocalDate start = safeDate(today.getYear(), Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)));
            if (start == null) return null;
            LocalDate end = start;
            if (m.find()) { LocalDate e = safeDate(today.getYear(), Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2))); if (e != null && !e.isBefore(start)) end = e; }
            return new LocalDate[]{start, end};
        }
        return null;
    }

    private static LocalDate[] parseDateRangeFromContext(String from, String to) {
        if (from == null || to == null || from.isBlank() || to.isBlank()) return null;
        try {
            LocalDateTime f = TimeUtil.parseUtc(from); LocalDateTime t = TimeUtil.parseUtc(to);
            if (f == null || t == null || !f.isBefore(t)) return null;
            return new LocalDate[]{TimeUtil.beijingDate(f), TimeUtil.beijingDate(t.minusNanos(1_000_000L))};
        } catch (RuntimeException e) { return null; }
    }
    private static LocalDate[] parseDateRangeFromContext(Map<String, Object> conv) {
        if (conv == null) return null;
        return parseDateRangeFromContext(str(conv.get("from")), str(conv.get("to")));
    }

    private static Integer parseHour(String q) {
        Matcher m = Pattern.compile("(?<!\\d)([01]?\\d|2[0-3])\\s*[点时](?:钟)?(?:\\s*(?:到|至|-|~)\\s*([01]?\\d|2[0-3])\\s*[点时]?)?").matcher(q);
        return m.find() ? Integer.parseInt(m.group(1)) : null;
    }
    private static int detectTopK(String q) {
        Matcher m = Pattern.compile("(?:前|top\\s*)?([0-9一二两三四五六七八九十]+)\\s*(?:款|个|名|种)").matcher(q.toLowerCase());
        if (m.find()) {
            String r = m.group(1);
            if (r.matches("\\d+")) return Math.max(1, Math.min(Integer.parseInt(r), 20));
            return switch (r) { case "一" -> 1; case "二","两" -> 2; case "三" -> 3; case "四" -> 4; case "五" -> 5; case "六" -> 6; case "七" -> 7; case "八" -> 8; case "九" -> 9; case "十" -> 10; default -> 10; };
        }
        if (q.contains("前三")) return 3;
        if (q.contains("前二")) return 2;
        if (q.contains("前五")) return 5;
        return 10;
    }
    private static String categoryName(String key, List<CategoryRow> cats) {
        for (CategoryRow c : cats) if (String.valueOf(c.getId()).equals(String.valueOf(key))) return c.getName();
        return "分类 " + key;
    }
    private static String productName(String id, List<ProductRow> active, List<CategoryRow> cats) {
        for (ProductRow p : active) if (String.valueOf(p.getId()).equals(String.valueOf(id))) return p.getName();
        return "商品 " + id;
    }
    private static String cnDate(String iso) {
        try { LocalDate d = LocalDate.parse(iso); return d.getMonthValue() + " 月 " + d.getDayOfMonth() + " 日"; }
        catch (Exception e) { return iso; }
    }
    private static String joinChineseDates(List<String> ds) {
        List<String> out = new ArrayList<>(); for (String d : ds) out.add(cnDate(d)); return String.join("、", out);
    }
    private static String joinHours(List<Integer> hours) {
        List<String> out = new ArrayList<>();
        for (int h : hours) out.add(String.format("%02d 点到 %02d 点", h, (h + 1) % 24));
        return String.join("、", out);
    }
    private static LocalDate fixedToday() {
        String fixed = System.getProperty("daily.assistant.today", System.getenv().getOrDefault("ASSISTANT_TODAY", ""));
        if (!fixed.isBlank()) { try { return LocalDate.parse(fixed.trim()); } catch (Exception ignored) {} }
        return LocalDate.now(TimeUtil.BEIJING);
    }
    private static LocalDate safeDate(int y, int m, int d) { try { return LocalDate.of(y, m, d); } catch (Exception e) { return null; } }
    private static String str(Object o) { return o == null ? null : String.valueOf(o); }
    private static String convString(Map<String, Object> conv, String k) { return conv == null ? null : str(conv.get(k)); }
    private static Integer convInt(Map<String, Object> conv, String k) {
        if (conv == null || conv.get(k) == null || String.valueOf(conv.get(k)).isBlank()) return null;
        try { return Integer.parseInt(String.valueOf(conv.get(k))); } catch (Exception e) { return null; }
    }
    private static List<ProductRow> productsFromContext(Map<String, Object> conv, List<ProductRow> active) {
        List<ProductRow> out = new ArrayList<>();
        if (conv == null) return out;
        Object ids = conv.get("recentProductIds");
        if (!(ids instanceof List<?>)) ids = conv.get("productIds");
        if (ids instanceof List<?> list) {
            for (Object id : list) for (ProductRow p : active) if (String.valueOf(p.getId()).equals(String.valueOf(id)) && !out.contains(p)) out.add(p);
            if (out.size() > 2) return new ArrayList<>(out.subList(0, 2));
        }
        return out;
    }
    private static Map<String, Object> baseFilters(String from, String to) {
        Map<String, Object> m = new LinkedHashMap<>(); m.put("source", "LIVE"); m.put("from", from); m.put("to", to); return m;
    }
    private static Map<String, Object> ctx(Map<String, Object> prev, String from, String to, String type,
                                           List<ProductRow> products, String category, Integer hour, String subject, String metric) {
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("from", from); c.put("to", to);
        c.put("explicitDate", EXPLICIT_DATE.get());
        if (type != null) c.put("type", type);
        if (category != null) c.put("categoryKey", category);
        if (hour != null) c.put("hour", hour);
        if (subject != null) c.put("subjectKey", subject);
        if (metric != null) c.put("metric", metric);
        List<Integer> pids = new ArrayList<>();
        if (products != null && !products.isEmpty()) {
            Map<String, Object> pm = new LinkedHashMap<>();
            for (ProductRow p : products) { pids.add(p.getId().intValue()); pm.put(String.valueOf(p.getId()), p.getName()); }
            c.put("productIds", pids); c.put("productNames", pm);
            List<Integer> recent = new ArrayList<>();
            Object prevRecent = prev == null ? null : (prev.get("recentProductIds") != null ? prev.get("recentProductIds") : prev.get("productIds"));
            if (prevRecent instanceof List<?> pl) for (Object o : pl) { int id = Integer.parseInt(String.valueOf(o)); if (!recent.contains(id)) recent.add(id); }
            for (Integer id : pids) if (!recent.contains(id)) recent.add(id);
            if (recent.size() > 2) recent = recent.subList(recent.size() - 2, recent.size());
            c.put("recentProductIds", recent);
        } else if (prev != null) {
            for (String k : List.of("recentProductIds", "productIds", "productNames")) if (prev.get(k) != null) c.put(k, prev.get(k));
        }
        return c;
    }
    private Map<String, Object> result(String answer, String tool, Map<String, Object> filters,
                                       List<Map<String, Object>> rows, Map<String, Object> context) {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("answer", answer); data.put("tool", tool); data.put("filters", filters == null ? Map.of() : filters);
        data.put("rows", rows == null ? List.of() : rows);
        data.put("asOf", TimeUtil.formatUtc(TimeUtil.nowUtc()));
        data.put("engine", "rule"); data.put("degraded", false); data.put("context", context);
        return data;
    }
}
