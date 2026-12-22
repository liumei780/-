package com.daily.shop.assistant;

import com.daily.shop.common.TimeUtil;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 未配置真实模型时的确定性工具规划器。支持显式日期优先，缺省继承页面传入的结构化日期范围。
 */
public final class RuleBasedPlanner {
    private static final Pattern DATE_CN =
            Pattern.compile("(\\d{4})\\s*年\\s*(\\d{1,2})\\s*月\\s*(\\d{1,2})\\s*日");
    private static final Pattern DATE_ISO =
            Pattern.compile("(\\d{4})-(\\d{1,2})-(\\d{1,2})");
    private static final Pattern DATE_MD =
            Pattern.compile("(\\d{1,2})\\s*月\\s*(\\d{1,2})\\s*日");
    private static final Pattern CN_NUM_TOPK =
            Pattern.compile("([0-9一二两三四五六七八九十]+)\\s*(?:个|款|名|种)|(?:前|top\\s*|TOP\\s*)([0-9一二两三四五六七八九十]+)");

    private RuleBasedPlanner() {
    }

    public static Plan plan(String question, String sourceParam) {
        return plan(question, sourceParam, null, null);
    }

    public static Plan plan(String question, String sourceParam, String contextFrom, String contextTo) {
        String q = question == null ? "" : question.trim();
        if (q.isEmpty()) {
            return Plan.answer("请输入要统计的问题，例如：2026年12月1日抽纸加购多少次？");
        }
        String type = detectType(q);
        boolean trend = containsAny(q, "趋势", "每天", "每日", "按天", "日趋势");
        boolean categories = containsAny(q, "类目", "品类", "分类", "热门类目");
        boolean sales = containsAny(q, "售出", "卖出", "销量", "卖了多少", "成交件数", "完成收款", "实际卖", "售出件数");
        boolean peaks = containsAny(q, "高峰", "时段", "几点", "哪个小时", "一小时");
        boolean productRanking = containsAny(q, "热门商品", "商品排行", "商品榜", "哪款商品", "哪个商品", "最多")
                && (type != null || sales || containsAny(q, "商品"));
        int topK = detectTopK(q);
        boolean singularCategory = categories && topK == 10 && (q.contains("哪个") || q.contains("最多"));

        LocalDateTime[] explicit = detectRange(q, contextFrom);
        LocalDateTime[] context = parseContext(contextFrom, contextTo);
        LocalDateTime[] range = explicit != null ? explicit : context;
        if (range == null) {
            return Plan.answer("请提供统计时间（北京时间），例如“2026年12月1日”或“2026年12月1日至2026年12月7日”。");
        }

        Map<String, Object> args = new LinkedHashMap<>();
        args.put("source", "LIVE");
        args.put("from", TimeUtil.formatUtc(range[0]));
        args.put("to", TimeUtil.formatUtc(range[1]));
        String tool;
        if (sales) {
            tool = "completedSales";
            boolean ranking = !containsAny(q, "分别") && (containsAny(q, "哪款", "哪个", "排行", "最多", "前")
                    || (type == null && !q.contains("多少")));
            args.put("ranking", ranking);
            args.put("topK", topK);
        } else if (peaks) {
            tool = "purchasePeaks";
            if (type != null) args.put("type", type);
        } else if (productRanking && !categories) {
            tool = "topProducts";
            args.put("topK", topK);
            if (type != null) args.put("type", type);
        } else if (categories) {
            tool = "topCategories";
            args.put("topK", singularCategory ? 20 : topK);
            if (type != null) args.put("type", type);
        } else if (trend) {
            tool = "trendByDay";
            if (type != null) args.put("type", type);
        } else {
            tool = "countByType";
            if (type != null) args.put("type", type);
        }
        return new Plan(tool, args, null);
    }

    private static LocalDateTime[] parseContext(String from, String to) {
        if (from == null || to == null || from.isBlank() || to.isBlank()) return null;
        try {
            LocalDateTime f = TimeUtil.parseUtc(from.trim());
            LocalDateTime t = TimeUtil.parseUtc(to.trim());
            if (f == null || t == null || !f.isBefore(t)) return null;
            return new LocalDateTime[]{f, t};
        } catch (RuntimeException e) {
            return null;
        }
    }

    private static String detectType(String q) {
        if (q.contains("加购") || q.contains("加入购物车") || q.contains("购物车") || q.toLowerCase().contains("cart")) return "cart";
        if (q.contains("收藏") || q.toLowerCase().contains("fav")) return "fav";
        if (q.contains("购买") || q.contains("下单") || q.toLowerCase().contains("buy")) return "buy";
        if (q.contains("浏览") || q.contains("查看") || q.contains("访问") || q.toLowerCase().contains("pv")) return "pv";
        return null;
    }

    private static int detectTopK(String q) {
        Matcher m = CN_NUM_TOPK.matcher(q);
        if (m.find()) {
            String raw = m.group(1) != null ? m.group(1) : m.group(2);
            if (raw.matches("\\d+")) return Math.max(1, Math.min(Integer.parseInt(raw), 20));
            return switch (raw) {
                case "一" -> 1; case "二", "两" -> 2; case "三" -> 3; case "四" -> 4;
                case "五" -> 5; case "六" -> 6; case "七" -> 7; case "八" -> 8;
                case "九" -> 9; case "十" -> 10; default -> 10;
            };
        }
        return 10;
    }

    private static LocalDateTime[] detectRange(String q, String contextFrom) {
        int defaultYear = LocalDate.now(TimeUtil.BEIJING).getYear();
        if (contextFrom != null && contextFrom.length() >= 4) {
            try { defaultYear = Integer.parseInt(contextFrom.substring(0, 4)); } catch (RuntimeException ignored) {}
        }
        Matcher cn = DATE_CN.matcher(q);
        if (cn.find()) {
            LocalDate start = safeDate(Integer.parseInt(cn.group(1)), Integer.parseInt(cn.group(2)), Integer.parseInt(cn.group(3)));
            if (start == null) return null;
            LocalDate end = start;
            Matcher secondCn = DATE_CN.matcher(q.substring(cn.end()));
            if (secondCn.find()) {
                LocalDate candidate = safeDate(Integer.parseInt(secondCn.group(1)), Integer.parseInt(secondCn.group(2)), Integer.parseInt(secondCn.group(3)));
                if (candidate != null && !candidate.isBefore(start)) end = candidate;
            } else {
                Matcher secondMd = DATE_MD.matcher(q.substring(cn.end()));
                if (secondMd.find()) {
                    LocalDate candidate = safeDate(start.getYear(), Integer.parseInt(secondMd.group(1)), Integer.parseInt(secondMd.group(2)));
                    if (candidate != null && !candidate.isBefore(start)) end = candidate;
                }
            }
            return dayRange(start, end);
        }
        Matcher iso = DATE_ISO.matcher(q);
        if (iso.find()) {
            LocalDate start = safeDate(Integer.parseInt(iso.group(1)), Integer.parseInt(iso.group(2)), Integer.parseInt(iso.group(3)));
            if (start == null) return null;
            LocalDate end = start;
            Matcher second = DATE_ISO.matcher(q.substring(iso.end()));
            if (second.find()) {
                LocalDate candidate = safeDate(Integer.parseInt(second.group(1)), Integer.parseInt(second.group(2)), Integer.parseInt(second.group(3)));
                if (candidate != null && !candidate.isBefore(start)) end = candidate;
            }
            return dayRange(start, end);
        }
        Matcher md = DATE_MD.matcher(q);
        if (md.find()) {
            LocalDate start = safeDate(defaultYear, Integer.parseInt(md.group(1)), Integer.parseInt(md.group(2)));
            if (start == null) return null;
            LocalDate end = start;
            Matcher second = DATE_MD.matcher(q.substring(md.end()));
            if (second.find()) {
                LocalDate candidate = safeDate(defaultYear, Integer.parseInt(second.group(1)), Integer.parseInt(second.group(2)));
                if (candidate != null && !candidate.isBefore(start)) end = candidate;
            }
            return dayRange(start, end);
        }
        return null;
    }

    private static LocalDateTime[] dayRange(LocalDate start, LocalDate end) {
        return new LocalDateTime[]{
                TimeUtil.beijingDayStartUtc(start),
                TimeUtil.beijingDayStartUtc(end.plusDays(1))
        };
    }

    private static LocalDate safeDate(int year, int month, int day) {
        try { return LocalDate.of(year, month, day); } catch (RuntimeException e) { return null; }
    }

    private static boolean containsAny(String text, String... keywords) {
        for (String keyword : keywords) if (text.contains(keyword)) return true;
        return false;
    }

    public record Plan(String tool, Map<String, Object> args, String answer) {
        static Plan answer(String text) { return new Plan(null, Map.of(), text); }
    }
}
