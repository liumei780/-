package com.daily.shop.common.db;

import com.zaxxer.hikari.HikariDataSource;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.jdbc.core.JdbcTemplate;

import javax.sql.DataSource;
import java.util.HashMap;
import java.util.Map;

@Configuration
public class DataSourceConfig {

    @Bean(name = "primaryDataSource")
    @ConfigurationProperties("app.datasource.primary")
    public HikariDataSource primaryDataSource() {
        return new HikariDataSource();
    }

    @Bean(name = "replicaDataSource")
    @ConfigurationProperties("app.datasource.replica")
    public HikariDataSource replicaDataSource() {
        return new HikariDataSource();
    }

    @Bean(name = "analyticsDataSource")
    @ConfigurationProperties("app.datasource.analytics")
    public HikariDataSource analyticsDataSource() {
        return new HikariDataSource();
    }

    @Bean(name = "analyticsPrimaryDataSource")
    @ConfigurationProperties("app.datasource.analytics-primary")
    public HikariDataSource analyticsPrimaryDataSource() {
        return new HikariDataSource();
    }

    @Bean
    @Primary
    public DataSource dataSource(@Qualifier("primaryDataSource") HikariDataSource primary,
                                 @Qualifier("replicaDataSource") HikariDataSource replica,
                                 ReplicaHealth replicaHealth) {
        RoutingDataSource routing = new RoutingDataSource(replicaHealth);
        Map<Object, Object> targets = new HashMap<>();
        targets.put(Db.PRIMARY, primary);
        targets.put(Db.REPLICA, replica);
        routing.setTargetDataSources(targets);
        routing.setDefaultTargetDataSource(primary);
        routing.afterPropertiesSet();
        return routing;
    }

    /** 运营助手专用只读连接（analytics_ro，仅列级 SELECT 权限）。 */
    @Bean(name = "analyticsJdbcTemplate")
    public JdbcTemplate analyticsJdbcTemplate(@Qualifier("analyticsDataSource") DataSource ds) {
        JdbcTemplate template = new JdbcTemplate(ds);
        template.setQueryTimeout(25);
        return template;
    }

    /** 从库不可用时，运营助手改用主库上的 analytics_ro 只读账号（列级 SELECT 权限）。 */
    @Bean(name = "analyticsPrimaryJdbcTemplate")
    public JdbcTemplate analyticsPrimaryJdbcTemplate(
            @Qualifier("analyticsPrimaryDataSource") DataSource ds) {
        JdbcTemplate template = new JdbcTemplate(ds);
        template.setQueryTimeout(25);
        return template;
    }
}
