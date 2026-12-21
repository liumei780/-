package com.daily.shop;
import com.daily.shop.analytics.*;
import com.daily.shop.common.db.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.data.redis.core.*;
import org.junit.jupiter.api.Test;
import java.util.*;
import java.lang.reflect.Proxy;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import java.time.LocalDateTime;
import static org.junit.jupiter.api.Assertions.*;
class LocalReviewTest {
 static class Health extends ReplicaHealth {
  long epoch=1;
  boolean state=true;
  Health(){super(new DriverManagerDataSource(),5,30000,true);}
  public boolean isReplicaUsable(){return state;}
  public long getTransitionEpoch(){return epoch;}
 }
 static class Probe extends RoutingDataSource {
   Probe(ReplicaHealth h){super(h);}
   Object chosen(){return determineCurrentLookupKey();}
 }
 static class InMemoryRedis extends StringRedisTemplate {
   Map<String,String> store=new HashMap<>();
   boolean down=false;
   public ValueOperations<String,String> opsForValue(){
   return (ValueOperations<String,String>)Proxy.newProxyInstance(getClass().getClassLoader(),new Class[]{ValueOperations.class},(p,m,args)->{
      if(down)throw new IllegalStateException("redis down");
      String k=(String)args[0];
      switch(m.getName()){
       case "increment":long n=Long.parseLong(store.getOrDefault(k,"0"))+1;store.put(k,""+n);return n;
       case "get":return store.get(k);
       case "set":store.put(k,(String)args[1]);return null;
       default:throw new AssertionError(m.getName());
      }
     });
   }
 }
 static class Q extends AnalyticsQueryService {
  Health health; int pv=1; boolean flip=false; Object chosen;
  Q(Health h){super(null);health=h;}
  public Map<String,Object> overview(String s,LocalDateTime from,LocalDateTime to,int topK){
   if(flip)health.state=false;
   chosen=new Probe(health).chosen();
   var result=new LinkedHashMap<String,Object>();result.put("pv",pv);return result;
  }
 }
 @Test void check() {
   var h=new Health();var q=new Q(h);var redis=new InMemoryRedis();
   var s=new AnalyticsService(q,h,redis,new ObjectMapper(),60);
   assertEquals(1,s.overview("LIVE",null,null,9).get("pv"));
   assertEquals(true,s.overview("LIVE",null,null,9).get("cached"));
   q.pv=2;h.epoch++;redis.down=true;
   var b=s.overview("LIVE",null,null,9);assertEquals(2,b.get("pv"));
   redis.down=false;
   var c=s.overview("LIVE",null,null,9);
   System.out.println("PROBE warm=1 redis offline="+b.get("pv")+" after reconnect="+c.get("pv")+" path="+c.get("readPath"));
   q.flip=true;
   var r=s.overview("LIVE",null,null,10);
   System.out.println("PROBE route chosen="+q.chosen+" reported="+r.get("originDb"));
   assertAll(()->assertEquals(2,c.get("pv"),"stale after Redis reconnect"),()->assertEquals(q.chosen.toString(),r.get("originDb"),"incorrect routing metadata"));
 }
}
