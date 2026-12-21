#!/bin/sh
# All three launchers run this file in the Compose network.
set -eu
export MYSQL_PWD="${MYSQL_ROOT_PASSWORD:?missing MYSQL_ROOT_PASSWORD}"
primary=${PRIMARY_HOST:-mysql-primary}
replica=${REPLICA_HOST:-mysql-replica}
tries=${REPLICA_WAIT_TRIES:-60}
fail() { echo "Replication: $*" >&2; exit 1; }
query() { mysql --connect-timeout=4 -h"$1" -uroot -BN -e "$2"; }
field() { printf '%s\n' "$status" | awk -v k="$1:" '$1==k {print $2;exit}'; }
tables="SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='daily_shop' AND table_name IN ('behavior_event','cart_add_request')"
[ "$(query "$primary" "$tables")" = 2 ] || fail "primary missing schema or V004. Apply V004 on primary after backup."
uuid=$(query "$primary" 'SELECT @@server_uuid')
[ -n "$uuid" ] && [ "$uuid" != "$(query "$replica" 'SELECT @@server_uuid')" ] || fail "invalid source/replica pair"
[ "$(query "$primary" 'SELECT @@gtid_mode')" = ON ] && [ "$(query "$replica" 'SELECT @@gtid_mode')" = ON ] || fail "GTID is required"
status=$(mysql --connect-timeout=4 -h"$replica" -uroot -e 'SHOW REPLICA STATUS\G' )
if [ -z "$status" ]; then
  [ "$(query "$replica" "$tables")" = 0 ] || fail "unconfigured replica already contains business tables"
  case "$REPL_PASSWORD" in *[!a-zA-Z0-9_@.,+=:-]*|'') fail "invalid replication password format";; esac
  [ "$primary" = mysql-primary ] || fail "unexpected primary host"
  # V003 provisions repl. Only a fresh replica requires configuration.
  mysql -h"$replica" -uroot <<SQL
CHANGE REPLICATION SOURCE TO SOURCE_HOST='mysql-primary', SOURCE_PORT=3306,
 SOURCE_USER='repl', SOURCE_PASSWORD='$REPL_PASSWORD', SOURCE_AUTO_POSITION=1,
 GET_SOURCE_PUBLIC_KEY=1, SOURCE_CONNECT_RETRY=5, SOURCE_RETRY_COUNT=10;
START REPLICA;
SQL
else
  echo "Existing replication channel: validating without reconfiguration"
fi
i=0
while [ "$i" -lt "$tries" ]; do
  status=$(mysql --connect-timeout=4 -h"$replica" -uroot -e 'SHOW REPLICA STATUS\G' )
  [ "$(printf '%s\n' "$status" | awk '$1=="Source_Host:"{n++}END{print n+0}')" = 1 ] || fail "expected one channel"
  [ "$(field Source_Host)" = "$primary" ] && [ "$(field Source_Port)" = 3306 ] && [ "$(field Auto_Position)" = 1 ] || fail "wrong source or GTID auto-position disabled"
  src=$(field Source_UUID)
  [ -z "$src" ] || [ "$src" = "$uuid" ] || fail "wrong source UUID"
  io=$(field Replica_IO_Running)
  sql=$(field Replica_SQL_Running)
  lag=$(field Seconds_Behind_Source)
  ioe=$(field Last_IO_Errno)
  sqle=$(field Last_SQL_Errno)
  [ "$sqle" = 0 ] || fail "SQL thread error $sqle"
  count=$(query "$replica" "$tables")
  case "$lag" in 0|1|2|3|4|5) ok=yes;; *) ok=no;; esac
  if [ "$io" = Yes ] && [ "$sql" = Yes ] && [ "$ok" = yes ] && [ "$ioe" = 0 ] && [ "$src" = "$uuid" ] && [ "$count" = 2 ]; then
    echo "replication ready: IO=Yes SQL=Yes GTID=ON sourceUUID=matched lag=$lag V004=present"
    exit 0
  fi
  i=$((i+1))
  if [ "$i" -lt "$tries" ]; then sleep 2; fi
done
fail "timeout IO=$io SQL=$sql lag=$lag IO_error=$ioe SQL_error=$sqle required_tables=$count. Check SHOW REPLICA STATUS; stopped channels must be resumed explicitly."
