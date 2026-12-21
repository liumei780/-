package com.daily.shop.analytics;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.time.LocalDateTime;
import java.util.List;

@Mapper
public interface AnalyticsMapper {
    List<SourceCount> sourceCounts();

    EventBoundary boundary(@Param("source") String source);

    List<DailyTypeCount> dailyTypeCounts(@Param("source") String source,
                                         @Param("from") LocalDateTime from,
                                         @Param("to") LocalDateTime to);

    List<CategoryCount> topCategories(@Param("source") String source,
                                      @Param("from") LocalDateTime from,
                                      @Param("to") LocalDateTime to,
                                      @Param("topK") int topK);

    List<EventRow> findEvents(@Param("source") String source,
                              @Param("subjectKey") String subjectKey,
                              @Param("categoryKey") String categoryKey,
                              @Param("eventType") String eventType,
                              @Param("itemKey") String itemKey,
                              @Param("hour") Integer hour,
                              @Param("from") LocalDateTime from,
                              @Param("to") LocalDateTime to,
                              @Param("cursorTime") LocalDateTime cursorTime,
                              @Param("cursorId") Long cursorId,
                              @Param("limit") int limit);

    long countEvents(@Param("source") String source,
                     @Param("subjectKey") String subjectKey,
                     @Param("categoryKey") String categoryKey,
                     @Param("eventType") String eventType,
                     @Param("itemKey") String itemKey,
                     @Param("hour") Integer hour,
                     @Param("from") LocalDateTime from,
                     @Param("to") LocalDateTime to);

    List<HourCount> purchaseHours(@Param("source") String source,
                                  @Param("from") LocalDateTime from,
                                  @Param("to") LocalDateTime to);

    /** 运营助手：按类型统计，指定类型无结果时服务层补 0。 */
    List<TypeCount> countByType(@Param("source") String source,
                                @Param("from") LocalDateTime from,
                                @Param("to") LocalDateTime to,
                                @Param("type") String type);

    /** 运营助手：按北京时间自然日分组（可能缺口，服务层补零）。 */
    List<DailyTypeCount> trendByDay(@Param("source") String source,
                                    @Param("from") LocalDateTime from,
                                    @Param("to") LocalDateTime to,
                                    @Param("type") String type);
}
