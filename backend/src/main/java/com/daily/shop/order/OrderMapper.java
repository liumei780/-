package com.daily.shop.order;

import com.daily.shop.catalog.ProductRow;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

@Mapper
public interface OrderMapper {
    OrderRow findByRequestKey(@Param("buyerId") long buyerId,
                              @Param("requestKey") String requestKey);

    OrderRow findById(@Param("id") long id);

    OrderRow lockOrder(@Param("id") long id);

    Long lockCart(@Param("buyerId") long buyerId);

    int insertCart(@Param("buyerId") long buyerId);

    List<CartItemLockRow> lockCartItems(@Param("cartId") long cartId,
                                        @Param("ids") List<Long> ids);

    List<ProductRow> lockProducts(@Param("ids") List<Long> ids);

    List<InventoryRow> lockInventories(@Param("ids") List<Long> ids);

    int deductInventory(@Param("productId") long productId, @Param("qty") int qty);

    int addInventory(@Param("productId") long productId, @Param("qty") int qty);

    int insertOrder(OrderRow order);

    int insertOrderItem(OrderItemRow item);

    int insertStatusHistory(@Param("orderId") long orderId,
                            @Param("fromStatus") String fromStatus,
                            @Param("toStatus") String toStatus,
                            @Param("actorId") long actorId,
                            @Param("createdAt") LocalDateTime createdAt);

    int insertMovement(@Param("productId") long productId,
                       @Param("orderId") Long orderId,
                       @Param("actorId") long actorId,
                       @Param("kind") String kind,
                       @Param("delta") int delta,
                       @Param("balanceAfter") int balanceAfter,
                       @Param("reason") String reason,
                       @Param("opKey") String opKey,
                       @Param("createdAt") LocalDateTime createdAt);

    int insertBuyEvent(@Param("subjectKey") String subjectKey,
                       @Param("itemKey") String itemKey,
                       @Param("categoryKey") String categoryKey,
                       @Param("eventAt") LocalDateTime eventAt,
                       @Param("eventKey") String eventKey);

    int deleteCartItems(@Param("cartId") long cartId, @Param("ids") List<Long> ids);

    int settleOrder(@Param("id") long id, @Param("clerkId") long clerkId,
                    @Param("amount") BigDecimal amount, @Param("settledAt") LocalDateTime settledAt);

    Map<String, Object> staffSummary(@Param("from") LocalDateTime from, @Param("to") LocalDateTime to);

    int updateOrderStatus(@Param("id") long id,
                          @Param("fromStatus") String fromStatus,
                          @Param("toStatus") String toStatus);

    List<OrderItemRow> findItems(@Param("orderId") long orderId);

    List<StatusHistoryRow> findHistory(@Param("orderId") long orderId);

    List<OrderRow> listBuyerOrders(@Param("buyerId") long buyerId,
                                   @Param("limit") int limit);

    List<OrderRow> findStaffRecords(@Param("scope") String scope,
                                    @Param("from") LocalDateTime from, @Param("to") LocalDateTime to,
                                    @Param("keywordId") Long keywordId,
                                    @Param("limit") int limit, @Param("offset") int offset);
    long countStaffRecords(@Param("scope") String scope,
                           @Param("from") LocalDateTime from, @Param("to") LocalDateTime to,
                           @Param("keywordId") Long keywordId);
    List<OrderRow> findReceipts(@Param("from") LocalDateTime from, @Param("to") LocalDateTime to,
                                @Param("keywordId") Long keywordId,
                                @Param("limit") int limit, @Param("offset") int offset);
    long countReceipts(@Param("from") LocalDateTime from, @Param("to") LocalDateTime to,
                       @Param("keywordId") Long keywordId);
    Map<String, Object> receiptSummary(@Param("from") LocalDateTime from, @Param("to") LocalDateTime to,
                                       @Param("keywordId") Long keywordId);
    List<OrderRow> listStaffOrders(@Param("status") String status,
                                   @Param("from") LocalDateTime from,
                                   @Param("to") LocalDateTime to,
                                   @Param("keywordId") Long keywordId,
                                   @Param("limit") int limit);
    List<OrderRow> listBuyerOrdersPage(@Param("buyerId") long buyerId,
                                       @Param("limit") int limit, @Param("offset") int offset);
    long countBuyerOrders(@Param("buyerId") long buyerId);
    List<OrderRow> listStaffOrdersPage(@Param("status") String status,
                                       @Param("from") LocalDateTime from,
                                       @Param("to") LocalDateTime to,
                                       @Param("keywordId") Long keywordId,
                                       @Param("cursorCreatedAt") LocalDateTime cursorCreatedAt,
                                       @Param("cursorId") Long cursorId,
                                       @Param("limit") int limit, @Param("offset") int offset);
    long countStaffOrders(@Param("status") String status,
                          @Param("from") LocalDateTime from,
                          @Param("to") LocalDateTime to,
                          @Param("keywordId") Long keywordId);
}
