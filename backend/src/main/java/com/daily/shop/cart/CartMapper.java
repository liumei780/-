package com.daily.shop.cart;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.time.LocalDateTime;
import java.util.List;

@Mapper
public interface CartMapper {
    Long findCartIdForUpdate(@Param("buyerId") long buyerId);

    Long findCartId(@Param("buyerId") long buyerId);

    int insertCart(@Param("buyerId") long buyerId);

    List<CartItemRow> findItems(@Param("cartId") long cartId);

    CartItemRow findItem(@Param("cartId") long cartId, @Param("itemId") long itemId);

    CartItemRow findItemByProduct(@Param("cartId") long cartId, @Param("productId") long productId);

    int addOrMerge(@Param("cartId") long cartId, @Param("productId") long productId,
                   @Param("qty") int qty);

    int updateQty(@Param("cartId") long cartId, @Param("itemId") long itemId,
                  @Param("qty") int qty, @Param("version") int version);

    int deleteItem(@Param("cartId") long cartId, @Param("itemId") long itemId);

    String findEventItemKey(@Param("eventKey") String eventKey);

    CartAddRequestRow findCartAddRequest(@Param("buyerId") long buyerId,
                                         @Param("requestKey") String requestKey);

    int insertCartAddRequest(@Param("buyerId") long buyerId,
                             @Param("requestKey") String requestKey,
                             @Param("productId") long productId,
                             @Param("qty") int qty,
                             @Param("createdAt") LocalDateTime createdAt);

    int insertCartEvent(@Param("subjectKey") String subjectKey,
                        @Param("itemKey") String itemKey,
                        @Param("categoryKey") String categoryKey,
                        @Param("eventAt") LocalDateTime eventAt,
                        @Param("eventKey") String eventKey);
}
