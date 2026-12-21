package com.daily.shop;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.MySQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import javax.sql.DataSource;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@AutoConfigureMockMvc
@Testcontainers
class ApiAndOrderIT {

    @Container
    static final MySQLContainer<?> MYSQL = new MySQLContainer<>("mysql:8.4.13")
            .withDatabaseName("daily_shop")
            .withUsername("shop")
            .withPassword("CHANGE_ME_BEFORE_USE")
            .withInitScript("test-init.sql");

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry registry) {
        String url = "jdbc:mysql://" + MYSQL.getHost() + ":" + MYSQL.getMappedPort(3306)
                + "/daily_shop?useUnicode=true&characterEncoding=utf8&connectionTimeZone=UTC"
                + "&forceConnectionTimeZoneToSession=true&allowPublicKeyRetrieval=true"
                + "&useSSL=false&allowLoadLocalInfile=true";
        registry.add("app.datasource.primary.jdbc-url", () -> url);
        registry.add("app.datasource.primary.username", () -> "shop");
        registry.add("app.datasource.primary.password", () -> "CHANGE_ME_BEFORE_USE");
        registry.add("app.datasource.replica.jdbc-url", () -> url);
        registry.add("app.datasource.replica.username", () -> "shop");
        registry.add("app.datasource.replica.password", () -> "CHANGE_ME_BEFORE_USE");
        registry.add("app.datasource.analytics.jdbc-url", () -> url);
        registry.add("app.datasource.analytics.username", () -> "analytics_ro");
        registry.add("app.datasource.analytics.password", () -> "CHANGE_ME_BEFORE_USE");
        registry.add("app.datasource.analytics-primary.jdbc-url", () -> url);
        registry.add("app.datasource.analytics-primary.username", () -> "analytics_ro");
        registry.add("app.datasource.analytics-primary.password", () -> "CHANGE_ME_BEFORE_USE");
        registry.add("app.replica.enabled", () -> "false");
        registry.add("spring.data.redis.port", () -> "6399");
        registry.add("spring.data.redis.timeout", () -> "200ms");
        registry.add("spring.data.redis.connect-timeout", () -> "200ms");
    }

    @Autowired MockMvc mockMvc;
    @Autowired TestRestTemplate rest;
    @Autowired ObjectMapper om;
    @Autowired @Qualifier("primaryDataSource") DataSource primaryDataSource;
    JdbcTemplate jdbc;

    @BeforeEach
    void setUp() {
        jdbc = new JdbcTemplate(primaryDataSource);
        jdbc.execute("DELETE FROM cart_add_request");
        jdbc.execute("DELETE FROM stock_movement WHERE kind <> 'INIT'");
        jdbc.execute("DELETE FROM order_status_history");
        jdbc.execute("DELETE FROM order_item");
        jdbc.execute("DELETE FROM shop_order");
        jdbc.execute("DELETE FROM cart_item");
        jdbc.execute("DELETE FROM behavior_event WHERE source='LIVE'");
        try { jdbc.execute("ALTER TABLE stock_movement DROP CHECK test_fail_movement"); } catch (Exception ignored) { }
        jdbc.update("UPDATE inventory SET available = CASE product_id WHEN 1 THEN 1 WHEN 2 THEN 10 ELSE 0 END");
    }

    private String login(String user) {
        ResponseEntity<String> r = rest.postForEntity("/api/v1/auth/login",
                Map.of("loginName", user, "password", "Passw0rd!"), String.class);
        assertEquals(200, r.getStatusCode().value());
        try {
            return om.readTree(r.getBody()).path("data").path("token").asText();
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    private ResponseEntity<String> call(HttpMethod method, String path, String token, Object body) {
        HttpHeaders h = new HttpHeaders();
        h.setContentType(MediaType.APPLICATION_JSON);
        if (token != null) h.setBearerAuth(token);
        return rest.exchange(path, method, new HttpEntity<>(body, h), String.class);
    }

    private JsonNode json(ResponseEntity<String> r) {
        try {
            return om.readTree(r.getBody());
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    private JsonNode addCart(String token, int productId, int qty, String key) {
        ResponseEntity<String> r = call(HttpMethod.POST, "/api/v1/cart/items", token,
                Map.of("productId", productId, "qty", qty, "requestKey", key));
        assertEquals(200, r.getStatusCode().value(), r.getBody());
        return json(r).path("data");
    }

    private JsonNode item(JsonNode cart, int productId) {
        for (JsonNode n : cart.path("items")) {
            if (n.path("productId").asText().equals(String.valueOf(productId))) return n;
        }
        throw new AssertionError("product not in cart: " + productId);
    }

    private void assertThreadClean() {
        assertNull(com.daily.shop.auth.UserContext.getOrNull());
        assertNull(com.daily.shop.common.RequestContext.requestId());
        assertNull(com.daily.shop.common.db.DataSourceContext.get());
        assertNull(com.daily.shop.common.db.DataSourceContext.getActual());
    }

    @Test
    void mockMvcValidationAndSecurity() throws Exception {
        mockMvc.perform(get("/api/v1/orders"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("UNAUTHORIZED"));
        mockMvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"loginName\":\"\",\"password\":\"\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("VALIDATION_ERROR"));

        String buyer = login("buyer_a");
        String buyerB = login("buyer_b");

        mockMvc.perform(get("/api/v1/staff/inventory").header("Authorization", "Bearer " + buyer))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value("FORBIDDEN"));
        assertThreadClean();
        mockMvc.perform(get("/api/v1/products").header("Authorization", "Bearer " + buyer))
                .andExpect(status().isOk());
        assertThreadClean();
        mockMvc.perform(get("/api/v1/orders"))
                .andExpect(status().isUnauthorized());

        mockMvc.perform(get("/api/v1/orders/999999").header("Authorization", "Bearer " + buyer))
                .andExpect(status().isNotFound());

        assertThreadClean();
        JsonNode cart = addCart(buyer, 1, 1, "it-cart-" + System.nanoTime());
        JsonNode s1 = item(cart, 1);
        ResponseEntity<String> created = call(HttpMethod.POST, "/api/v1/orders", buyer,
                Map.of("requestKey", "it-own-" + System.nanoTime(),
                        "items", List.of(Map.of("cartItemId", s1.path("id").asText(),
                                "version", s1.path("version").asInt()))));
        assertEquals(200, created.getStatusCode().value(), created.getBody());
        long orderId = json(created).path("data").path("id").asLong();

        mockMvc.perform(get("/api/v1/orders/" + orderId).header("Authorization", "Bearer " + buyerB))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value("FORBIDDEN"));
    }

    @Test
    void sameBuyerSameKeyConcurrentCheckout() throws Exception {
        String buyer = login("buyer_a");
        JsonNode cart = addCart(buyer, 1, 1, "it-c-" + System.nanoTime());
        JsonNode s1 = item(cart, 1);
        String requestKey = "it-same-" + System.nanoTime();
        Map<String, Object> payload = Map.of("requestKey", requestKey,
                "items", List.of(Map.of("cartItemId", s1.path("id").asText(),
                        "version", s1.path("version").asInt())));

        ExecutorService pool = Executors.newFixedThreadPool(2);
        CountDownLatch ready = new CountDownLatch(2);
        CountDownLatch start = new CountDownLatch(1);
        Future<ResponseEntity<String>> f1 = pool.submit(() -> {
            ready.countDown(); start.await();
            return call(HttpMethod.POST, "/api/v1/orders", buyer, payload);
        });
        Future<ResponseEntity<String>> f2 = pool.submit(() -> {
            ready.countDown(); start.await();
            return call(HttpMethod.POST, "/api/v1/orders", buyer, payload);
        });
        ready.await(); start.countDown();
        ResponseEntity<String> r1 = f1.get();
        ResponseEntity<String> r2 = f2.get();
        pool.shutdownNow();

        assertEquals(200, r1.getStatusCode().value(), r1.getBody());
        assertEquals(200, r2.getStatusCode().value(), r2.getBody());
        assertEquals(json(r1).path("data").path("id").asText(), json(r2).path("data").path("id").asText());
        assertEquals(1, jdbc.queryForObject("SELECT COUNT(*) FROM shop_order", Integer.class));
        assertEquals(1, jdbc.queryForObject("SELECT COUNT(*) FROM stock_movement WHERE kind='ORDER_DEDUCT'", Integer.class));
        assertEquals(1, jdbc.queryForObject("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='buy'", Integer.class));
        assertEquals(0, jdbc.queryForObject("SELECT available FROM inventory WHERE product_id=1", Integer.class));
    }

    @Test
    void rollbackAfterDeduction() throws Exception {
        String buyer = login("buyer_a");
        JsonNode cart = addCart(buyer, 1, 1, "it-r1-" + System.nanoTime());
        JsonNode s1 = item(cart, 1);
        cart = addCart(buyer, 2, 1, "it-r2-" + System.nanoTime());
        JsonNode s2 = item(cart, 2);
        // 在 S2 扣减流水写入时触发 CHECK 失败，证明两笔扣减后整笔回滚
        jdbc.execute("ALTER TABLE stock_movement ADD CONSTRAINT test_fail_movement "
                + "CHECK (NOT (product_id = 2 AND kind = 'ORDER_DEDUCT'))");
        try {
            ResponseEntity<String> r = call(HttpMethod.POST, "/api/v1/orders", buyer,
                    Map.of("requestKey", "it-rollback-" + System.nanoTime(),
                            "items", List.of(
                                    Map.of("cartItemId", s1.path("id").asText(), "version", s1.path("version").asInt()),
                                    Map.of("cartItemId", s2.path("id").asText(), "version", s2.path("version").asInt()))));
            assertEquals(500, r.getStatusCode().value(), r.getBody());
        } finally {
            try { jdbc.execute("ALTER TABLE stock_movement DROP CHECK test_fail_movement"); } catch (Exception ignored) { }
        }
        assertEquals(1, jdbc.queryForObject("SELECT available FROM inventory WHERE product_id=1", Integer.class));
        assertEquals(10, jdbc.queryForObject("SELECT available FROM inventory WHERE product_id=2", Integer.class));
        assertEquals(0, jdbc.queryForObject("SELECT COUNT(*) FROM shop_order", Integer.class));
        assertEquals(0, jdbc.queryForObject("SELECT COUNT(*) FROM order_item", Integer.class));
        assertEquals(0, jdbc.queryForObject("SELECT COUNT(*) FROM order_status_history", Integer.class));
        assertEquals(0, jdbc.queryForObject("SELECT COUNT(*) FROM stock_movement WHERE kind <> 'INIT'", Integer.class));
        assertEquals(0, jdbc.queryForObject("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='buy'", Integer.class));
        assertEquals(2, jdbc.queryForObject("SELECT COUNT(*) FROM cart_item WHERE cart_id=1", Integer.class));
    }

    @Test
    void cancelAndCompleteRace() throws Exception {
        String buyer = login("buyer_a");
        String clerk = login("clerk");
        JsonNode cart = addCart(buyer, 1, 1, "it-cc-" + System.nanoTime());
        JsonNode s1 = item(cart, 1);
        ResponseEntity<String> created = call(HttpMethod.POST, "/api/v1/orders", buyer,
                Map.of("requestKey", "it-race-" + System.nanoTime(),
                        "items", List.of(Map.of("cartItemId", s1.path("id").asText(),
                                "version", s1.path("version").asInt()))));
        assertEquals(200, created.getStatusCode().value(), created.getBody());
        long orderId = json(created).path("data").path("id").asLong();

        ExecutorService pool = Executors.newFixedThreadPool(2);
        CountDownLatch ready = new CountDownLatch(2);
        CountDownLatch start = new CountDownLatch(1);
        Future<ResponseEntity<String>> fc = pool.submit(() -> {
            ready.countDown(); start.await();
            return call(HttpMethod.POST, "/api/v1/orders/" + orderId + "/cancel", buyer, null);
        });
        Future<ResponseEntity<String>> fd = pool.submit(() -> {
            ready.countDown(); start.await();
            return call(HttpMethod.POST, "/api/v1/staff/orders/" + orderId + "/complete", clerk, null);
        });
        ready.await(); start.countDown();
        int sCancel = fc.get().getStatusCode().value();
        int sComplete = fd.get().getStatusCode().value();
        pool.shutdownNow();
        assertTrue((sCancel == 200 && sComplete == 409) || (sCancel == 409 && sComplete == 200),
                "statuses=" + sCancel + "," + sComplete);
        String status = jdbc.queryForObject("SELECT status FROM shop_order WHERE id=?", String.class, orderId);
        int returns = jdbc.queryForObject("SELECT COUNT(*) FROM stock_movement WHERE kind='CANCEL_RETURN' AND order_id=?", Integer.class, orderId);
        int inv = jdbc.queryForObject("SELECT available FROM inventory WHERE product_id=1", Integer.class);
        if ("CANCELLED".equals(status)) {
            assertEquals(1, returns);
            assertEquals(1, inv);
        } else {
            assertEquals("COMPLETED", status);
            assertEquals(0, returns);
            assertEquals(0, inv);
        }
        assertEquals(2, jdbc.queryForObject("SELECT COUNT(*) FROM order_status_history WHERE order_id=?", Integer.class, orderId));
    }
}
