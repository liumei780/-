package com.daily.shop.analytics;

import com.daily.shop.auth.RequireRole;
import com.daily.shop.catalog.ProductService;
import com.daily.shop.common.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/v1/ops")
@RequireRole("OPS")
public class OpsAnalyticsController {
    private final AnalyticsService analyticsService;
    private final ProductService productService;
    private final OpsCatalogAnalyticsService catalogAnalyticsService;

    public OpsAnalyticsController(AnalyticsService analyticsService, ProductService productService,
                                  OpsCatalogAnalyticsService catalogAnalyticsService) {
        this.analyticsService = analyticsService;
        this.productService = productService;
        this.catalogAnalyticsService = catalogAnalyticsService;
    }

    @GetMapping("/categories")
    @Operation(summary = "分析员只读类目列表")
    public ApiResponse<java.util.List<ProductService.CategoryDto>> categories() {
        return ApiResponse.ok(productService.categories());
    }

    @GetMapping("/products")
    @Operation(summary = "分析员只读商品目录（含图片/规格/分类）")
    public ApiResponse<java.util.List<ProductService.ProductDto>> products() {
        return ApiResponse.ok(productService.list(null, null, null, null));
    }

    @GetMapping("/purchase-peaks")
    @Operation(summary = "购买高峰分析", description = "按北京时间小时统计购买行为，日期首尾均包含")
    public ApiResponse<java.util.Map<String, Object>> purchasePeaks(
            @RequestParam(required = false) String source,
            @RequestParam String start,
            @RequestParam String end) {
        return ApiResponse.ok(analyticsService.purchasePeaks(source, start, end));
    }

    @GetMapping("/top-products")
    @Operation(summary = "热门商品图文榜", description = "按浏览量/收藏/加购/购买行为筛选，返回商品图片、规格、分类与次数")
    public ApiResponse<Map<String, Object>> topProducts(
            @RequestParam(required = false) String source,
            @RequestParam(required = false) String from,
            @RequestParam(required = false) String to,
            @RequestParam(required = false) String eventType,
            @RequestParam(required = false) Integer topK) {
        return ApiResponse.ok(catalogAnalyticsService.topProducts(source, from, to, eventType, topK));
    }

    @GetMapping("/overview")
    @Operation(summary = "运营概览", description = "来源计数、按北京时间自然日四类事件、热门类目；Redis 短时缓存")
    public ApiResponse<Map<String, Object>> overview(
            @RequestParam(required = false) String source,
            @RequestParam(required = false) String from,
            @RequestParam(required = false) String to,
            @RequestParam(required = false) Integer topK) {
        return ApiResponse.ok(analyticsService.overview(source, from, to, topK));
    }

    @GetMapping("/events")
    @Operation(summary = "行为明细", description = "按来源、用户、类目、时间筛选；游标深分页")
    public ApiResponse<Map<String, Object>> events(
            @RequestParam(required = false) String source,
            @RequestParam(required = false) String subjectKey,
            @RequestParam(required = false) String categoryKey,
            @RequestParam(required = false) String eventType,
            @RequestParam(required = false) String itemKey,
            @RequestParam(required = false) Integer hour,
            @RequestParam(required = false) String from,
            @RequestParam(required = false) String to,
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return ApiResponse.ok(analyticsService.events(source, subjectKey, categoryKey,
                eventType, itemKey, hour, from, to, cursor, limit));
    }
}
