package com.daily.shop.catalog;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.time.LocalDateTime;
import java.util.List;

@Mapper
public interface ProductMapper {
    List<ProductRow> findActive(@Param("categoryId") Long categoryId,
                                @Param("keyword") String keyword,
                                @Param("inStock") Boolean inStock,
                                @Param("sort") String sort);

    ProductRow findActiveById(@Param("id") long id);

    List<CategoryRow> findCategories();

    int recordView(@Param("subjectKey") String subjectKey,
                   @Param("itemKey") String itemKey,
                   @Param("categoryKey") String categoryKey,
                   @Param("eventAt") LocalDateTime eventAt,
                   @Param("eventKey") String eventKey);
}
