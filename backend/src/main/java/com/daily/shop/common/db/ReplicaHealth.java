package com.daily.shop.common.db;

import com.daily.shop.common.TimeUtil;
import jakarta.annotation.PostConstruct;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import javax.sql.DataSource;
import java.util.List;
import java.util.Map;

@Component
public class ReplicaHealth {
    private static final Logger log = LoggerFactory.getLogger(ReplicaHealth.class);

    private final JdbcTemplate replicaJdbc;
    private final long maxLagSeconds;
    private final long healthMaxAgeMs;
    private final boolean enabled;

    private volatile boolean available = false;
    private volatile boolean configured = false;
    private volatile long lagSeconds = -1;
    private volatile String lastError = "not checked";
    private volatile String checkedAt;
    private volatile long lastCheckedMillis = 0L;
    private volatile long transitionEpoch = 0L;
    private volatile boolean lastUsableState = false;

    public ReplicaHealth(@Qualifier("replicaDataSource") DataSource replicaDataSource,
                         @Value("${app.replica.max-lag-seconds:5}") long maxLagSeconds,
                         @Value("${app.replica.health-max-age-ms:30000}") long healthMaxAgeMs,
                         @Value("${app.replica.enabled:true}") boolean enabled) {
        this.replicaJdbc = new JdbcTemplate(replicaDataSource);
        this.maxLagSeconds = maxLagSeconds;
        this.healthMaxAgeMs = healthMaxAgeMs;
        this.enabled = enabled;
    }

    @PostConstruct
    public void init() {
        check();
    }

    @EventListener(ApplicationReadyEvent.class)
    public void onReady() {
        check();
    }

    @Scheduled(fixedDelayString = "${app.replica.check-interval-ms:10000}")
    public void check() {
        checkedAt = TimeUtil.formatUtc(TimeUtil.nowUtc());
        lastCheckedMillis = System.currentTimeMillis();
        if (!enabled) {
            configured = false;
            available = false;
            lagSeconds = -1;
            lastError = "replica disabled (single-db mode)";
            lastUsableState = false;
            return;
        }
        try {
            List<Map<String, Object>> rows = replicaJdbc.queryForList("SHOW REPLICA STATUS");
            if (rows.isEmpty()) {
                available = false;
                configured = false;
                lagSeconds = -1;
                lastError = "replica not configured";
                return;
            }
            Map<String, Object> row = rows.get(0);
            String io = string(row, "Replica_IO_Running", "Slave_IO_Running");
            String sql = string(row, "Replica_SQL_Running", "Slave_SQL_Running");
            Object lag = row.getOrDefault("Seconds_Behind_Source", row.get("Seconds_Behind_Master"));
            configured = true;
            lagSeconds = lag instanceof Number n ? n.longValue() : -1;
            available = "Yes".equalsIgnoreCase(io) && "Yes".equalsIgnoreCase(sql);
            lastError = available ? null : String.valueOf(row.get("Last_Error"));
        } catch (Exception e) {
            available = false;
            lagSeconds = -1;
            lastError = e.getMessage();
            log.debug("replica health check failed: {}", e.getMessage());
        } finally {
            lastCheckedMillis = System.currentTimeMillis();
            boolean usableNow = enabled && configured && available
                    && lagSeconds >= 0 && lagSeconds <= maxLagSeconds;
            if (usableNow && !lastUsableState) {
                transitionEpoch++;
            }
            lastUsableState = usableNow;
        }
    }

    private static String string(Map<String, Object> row, String first, String second) {
        Object v = row.get(first);
        if (v == null) {
            v = row.get(second);
        }
        return v == null ? null : v.toString();
    }

    /**
     * 严格判定：启用复制、配置存在、IO/SQL 双线程 Yes、延迟已知且 0<=lag<=阈值、
     * 健康探测结果未过期（默认 30 秒）时才允许路由到从库。
     */
    public boolean isReplicaUsable() {
        if (!enabled || !configured || !available) {
            return false;
        }
        if (lagSeconds < 0 || lagSeconds > maxLagSeconds) {
            return false;
        }
        return lastCheckedMillis > 0
                && System.currentTimeMillis() - lastCheckedMillis <= healthMaxAgeMs;
    }

    public boolean isEnabled() {
        return enabled;
    }

    public long getTransitionEpoch() {
        return transitionEpoch;
    }

    public boolean isHealthyFresh() {
        return lastCheckedMillis > 0
                && System.currentTimeMillis() - lastCheckedMillis <= healthMaxAgeMs;
    }

    public boolean isAvailable() {
        return available;
    }

    public boolean isConfigured() {
        return configured;
    }

    public long getLagSeconds() {
        return lagSeconds;
    }

    public String getLastError() {
        return lastError;
    }

    public String getCheckedAt() {
        return checkedAt;
    }
}
