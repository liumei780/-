package com.daily.shop.common.db;

import org.springframework.jdbc.datasource.lookup.AbstractRoutingDataSource;

public class RoutingDataSource extends AbstractRoutingDataSource {
    private final ReplicaHealth replicaHealth;

    public RoutingDataSource(ReplicaHealth replicaHealth) {
        this.replicaHealth = replicaHealth;
    }

    @Override
    protected Object determineCurrentLookupKey() {
        Db chosen = (DataSourceContext.get() == Db.REPLICA && replicaHealth.isReplicaUsable())
                ? Db.REPLICA : Db.PRIMARY;
        DataSourceContext.recordActual(chosen);
        return chosen;
    }
}
