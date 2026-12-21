#!/usr/bin/env bash
# The mysql and sleep commands are shell functions. No DB connection is made.
set -eu
cd "$(dirname "$0")/.."
export MYSQL_ROOT_PASSWORD=dummy REPL_PASSWORD=dummy REPLICA_WAIT_TRIES=1
mysql() {
  case "$*" in
    *'COUNT(*)'*) if [ "$scenario" = old_volume ]; then echo 1; else echo 2; fi ;;
    *'@@gtid_mode'*) echo ON ;;
    *'@@server_uuid'*) if [[ "$*" = *mysql-replica* ]]; then echo replica-id; else echo source-id; fi ;;
    *'SHOW REPLICA STATUS'*)
       echo 'Source_Host: mysql-primary'
       echo 'Source_Port: 3306'
       echo 'Auto_Position: 1'
       echo "Source_UUID: $uuid_test"
       echo 'Replica_IO_Running: Yes'
       echo "Replica_SQL_Running: $sql_test"
       echo "Seconds_Behind_Source: $lag_test"
       echo 'Last_IO_Errno: 0'
       echo "Last_SQL_Errno: $error_test" ;;
    *) echo 'unexpected command or channel reconfiguration' >&2; return 90 ;;
  esac
}
for scenario in healthy lag5 lag6 unknown sql_stopped wrong_source old_volume sql_error; do
  lag_test=0; sql_test=Yes; uuid_test=source-id; error_test=0; expected=1
  case $scenario in
     healthy) expected=0 ;;
     lag5) lag_test=5; expected=0 ;;
     lag6) lag_test=6 ;;
     unknown) lag_test=NULL ;;
     sql_stopped) sql_test=No ;;
     wrong_source) uuid_test=another-id ;;
     sql_error) error_test=1062 ;;
  esac
  set +e
  output=$(set -e; source ops/mysql/init-replication-container.sh 2>&1)
  rc=$?
  set -e
  echo "$scenario rc=$rc $output"
  [ "$rc" = "$expected" ] || exit 1
done
