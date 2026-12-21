package com.daily.shop.catalog;

import com.daily.shop.auth.RequireRole;
import com.daily.shop.common.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/v1")
@RequireRole("BUYER")
public class ProductController {
    private final ProductService productService;

    public ProductController(ProductService productService) {
        this.productService = productService;
    }

    @GetMapping("/products")
    @Operation(summary = "商品列表", description = "按类目与上架状态筛选，显示实时可用量")
    public ApiResponse<List<ProductService.ProductDto>> products(
            @RequestParam(required = false) Long categoryId,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false) Boolean inStock,
            @RequestParam(required = false) String sort) {
        return ApiResponse.ok(productService.list(categoryId, keyword, inStock, sort));
    }

    @GetMapping("/products/{id}")
    @Operation(summary = "商品详情")
    public ApiResponse<ProductService.ProductDto> product(@PathVariable long id) {
        return ApiResponse.ok(productService.detail(id));
    }

    @GetMapping("/categories")
    @Operation(summary = "类目列表")
    public ApiResponse<List<ProductService.CategoryDto>> categories() {
        return ApiResponse.ok(productService.categories());
    }

    @PostMapping("/products/{id}/views")
    @Operation(summary = "记录商品浏览", description = "同一 viewId 重复提交只写一条 pv")
    public ApiResponse<Void> view(@PathVariable long id, @Valid @RequestBody ViewRequest request) {
        productService.recordView(id, request.viewId());
        return ApiResponse.ok(null);
    }

    public record ViewRequest(@NotBlank(message = "不能为空") String viewId) {
    }
}
