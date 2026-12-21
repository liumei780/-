package com.daily.shop;
import static org.junit.jupiter.api.Assertions.*;
import java.util.*;
import java.time.LocalDateTime;
import com.daily.shop.analytics.*;
import com.daily.shop.common.db.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataAccessResourceFailureException;
class PrimaryRetryReviewTest {
 @Test void failAfterRouterChangedToPrimary() {
   var h=new LocalReviewTest.Health();
   var hits=new ArrayList<Object>();
   var q=new AnalyticsQueryService(null){
    public Map<String,Object> overview(String src,LocalDateTime from,LocalDateTime to,int k){
      h.state=false;
      hits.add(new LocalReviewTest.Probe(h).chosen());
      throw new DataAccessResourceFailureException("offline-only: primary unavailable");
    }
   };
   var svc=new AnalyticsService(q,h,new LocalReviewTest.InMemoryRedis(),new ObjectMapper(),60);
   assertThrows(DataAccessResourceFailureException.class,()->svc.overview("LIVE",null,null,10));
   System.out.println("PROBE decisions="+hits+" threadActualAfterThrow="+DataSourceContext.getActual());
   assertEquals(List.of(Db.PRIMARY),hits);
   assertNull(DataSourceContext.getActual());
   assertNull(DataSourceContext.get());
 }
}
