package com.daily.shop.stock;

import com.daily.shop.order.InventoryRow;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.time.LocalDateTime;
import java.util.List;

@Mapper
public interface StockMapper {
    List<StockRow> listInventory();

    InventoryRow lockInventory(@Param("productId") long productId);

    int addInventory(@Param("productId") long productId, @Param("qty") int qty);

    MovementRow findMovementByOpKey(@Param("opKey") String opKey);

    int insertMovement(@Param("productId") long productId,
                       @Param("actorId") long actorId,
                       @Param("kind") String kind,
                       @Param("delta") int delta,
                       @Param("balanceAfter") int balanceAfter,
                       @Param("reason") String reason,
                       @Param("opKey") String opKey,
                       @Param("createdAt") LocalDateTime createdAt);

    List<MovementRow> listMovements(@Param("productId") long productId,
                                    @Param("limit") int limit);
}
