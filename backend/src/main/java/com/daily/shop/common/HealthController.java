package com.daily.shop.common;

import com.daily.shop.assistant.AssistantModelClient;
import com.daily.shop.common.db.ReplicaHealth;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.data.redis.connection.RedisConnection;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.RestController;

import javax.sql.DataSource;
import java.sql.Connection;
import java.sql.Statement;
import java.util.LinkedHashMap;
import java.util.Map;

@RestController
@RequestMapping("/api/v1/health")
public class HealthController {
    private final DataSource primaryDataSource;
    private final ReplicaHealth replicaHealth;
    private final StringRedisTemplate redis;
    private final AssistantModelClient modelClient;
    private final String instanceId;

    public HealthController(@Qualifier("primaryDataSource") DataSource primaryDataSource,
                            ReplicaHealth replicaHealth, StringRedisTemplate redis,
                            AssistantModelClient modelClient,
                            @org.springframework.beans.factory.annotation.Value("${app.instance-id:daily-shop}") String instanceId) {
        this.primaryDataSource = primaryDataSource;
        this.replicaHealth = replicaHealth;
        this.redis = redis;
        this.modelClient = modelClient;
        this.instanceId = instanceId;
    }

    @GetMapping("/live")
    public ResponseEntity<ApiResponse<Map<String, Object>>> live() {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("status", "UP");
        data.put("instanceId", instanceId);
        data.put("asOf", TimeUtil.formatUtc(TimeUtil.nowUtc()));
        return ResponseEntity.ok(ApiResponse.ok(data));
    }

    @GetMapping
    public ResponseEntity<ApiResponse<Map<String, Object>>> health() {
        String primaryId = checkPrimary();
        boolean primaryOk = primaryId != null;
        boolean redisOk = checkRedis();
        Map<String, Object> replica = new LinkedHashMap<>();
        replica.put("enabled", replicaHealth.isEnabled());
        replica.put("configured", replicaHealth.isConfigured());
        replica.put("available", replicaHealth.isAvailable());
        replica.put("usable", replicaHealth.isReplicaUsable());
        replica.put("healthyFresh", replicaHealth.isHealthyFresh());
        replica.put("lagSeconds", replicaHealth.getLagSeconds());
        replica.put("lastError", replicaHealth.getLastError());
        replica.put("checkedAt", replicaHealth.getCheckedAt());
        Map<String, Object> checks = new LinkedHashMap<>();
        checks.put("primary", primaryOk ? "UP" : "DOWN");
        checks.put("replica", replica);
        checks.put("redis", redisOk ? "UP" : "DOWN");
        checks.put("modelConfigured", modelClient.configured());
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("status", primaryOk ? "UP" : "DOWN");
        data.put("instanceId", instanceId);
        data.put("mode", replicaHealth.isEnabled() ? "primary-replica" : "single-db");
        data.put("checks", checks);
        if ("daily-shop-lab".equals(instanceId) && primaryOk) {
            data.put("labDbFingerprint", java.util.UUID.nameUUIDFromBytes(
                    primaryId.getBytes(java.nio.charset.StandardCharsets.UTF_8)).toString());
        }
        data.put("asOf", TimeUtil.formatUtc(TimeUtil.nowUtc()));
        if (!primaryOk) {
            return ResponseEntity.status(503).body(new ApiResponse<>("SERVICE_UNAVAILABLE",
                    "数据库主库不可用", data, RequestContext.requestId()));
        }
        return ResponseEntity.ok(ApiResponse.ok(data));
    }

    private String checkPrimary() {
        try (Connection connection = primaryDataSource.getConnection();
             Statement statement = connection.createStatement()) {
            statement.setQueryTimeout(3);
            try (var rs = statement.executeQuery("SELECT @@server_uuid")) {
                return rs.next() ? rs.getString(1) : null;
            }
        } catch (Exception e) {
            return null;
        }
    }

    private boolean checkRedis() {
        try (RedisConnection connection = redis.getConnectionFactory().getConnection()) {
            return "PONG".equalsIgnoreCase(connection.ping());
        } catch (Exception e) {
            return false;
        }
    }
}
