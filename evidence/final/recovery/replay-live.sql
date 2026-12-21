# The proper term is pseudo_replica_mode, but we use this compatibility alias
# to make the statement usable on server versions 8.0.24 and older.
/*!50530 SET @@SESSION.PSEUDO_SLAVE_MODE=1*/;
/*!50003 SET @OLD_COMPLETION_TYPE=@@COMPLETION_TYPE,COMPLETION_TYPE=0*/;
DELIMITER /*!*/;
# at 127
#261216  9:00:55 server id 1  end_log_pos 127 CRC32 0x3de59022 	Start: binlog v 4, server v 8.4.13 created 261216  9:00:55 at startup
ROLLBACK/*!*/;
BINLOG '
R1Miaw8BAAAAewAAAH8AAAAAAAQAOC40LjEzAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
AAAAAAAAAAAAAAAAAABHUyJrEwANAAgAAAAABAAEAAAAYwAEGggAAAAAAAACAAAACgoKKioAEjQA
CigAAAEikOU9
'/*!*/;
/*!50616 SET @@SESSION.GTID_NEXT='AUTOMATIC'*//*!*/;
# at 198
# at 277
#261216  9:05:31 server id 1  end_log_pos 366 CRC32 0x6c91cae0 	Query	thread_id=15	exec_time=0	error_code=0
SET TIMESTAMP=1797411931/*!*/;
SET @@session.pseudo_thread_id=15/*!*/;
SET @@session.foreign_key_checks=1, @@session.sql_auto_is_null=0, @@session.unique_checks=1, @@session.autocommit=1/*!*/;
SET @@session.sql_mode=1168113696/*!*/;
SET @@session.auto_increment_increment=1, @@session.auto_increment_offset=1/*!*/;
/*!\C utf8mb4 *//*!*/;
SET @@session.character_set_client=255,@@session.collation_connection=255,@@session.collation_server=255/*!*/;
SET @@session.time_zone='+00:00'/*!*/;
SET @@session.lc_time_names=0/*!*/;
SET @@session.collation_database=DEFAULT/*!*/;
/*!80011 SET @@session.default_collation_for_utf8mb4=255*//*!*/;
BEGIN
/*!*/;
# at 366
#261216  9:05:31 server id 1  end_log_pos 459 CRC32 0x70311ae2 	Table_map: `daily_shop`.`behavior_event` mapped to number 129
# at 459
#261216  9:05:31 server id 1  end_log_pos 570 CRC32 0x6ce83983 	Write_rows: table id 129 flags: STMT_END_F

BINLOG '
W1QiaxMBAAAAXQAAAMsBAAAAAIEAAAAAAAEACmRhaWx5X3Nob3AADmJlaGF2aW9yX2V2ZW50AAkI
Dw8PDw8SCA8NQAAAAQABAAEgAAMAApgAAQEAAgP8/wDiGjFw
W1Qiax4BAAAAbwAAADoCAAAAAIEAAAAAAAEAAgAJ//+AAFkAEAAAAAAABExJVkUBADEBADEBADEC
cHaZu6CRXxnwJwBQVjoxOjE6YzAzNWIwMTQwNzhkNDY5OThhNWZlNzFlNmFjZjgyNjKDOehs
'/*!*/;
# at 570
#261216  9:05:31 server id 1  end_log_pos 601 CRC32 0x94c1b0e4 	Xid = 839
COMMIT/*!*/;
# at 601
#261216  9:05:31 server id 1  end_log_pos 648 CRC32 0x4a18e4c3 	Rotate to mysql-bin.000006  pos: 4
# at 4
#261216  9:05:31 server id 1  end_log_pos 127 CRC32 0x5ccc3e51 	Start: binlog v 4, server v 8.4.13 created 261216  9:05:31
BINLOG '
W1Qiaw8BAAAAewAAAH8AAAAAAAQAOC40LjEzAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
AAAAAAAAAAAAAAAAAAAAAAAAEwANAAgAAAAABAAEAAAAYwAEGggAAAAAAAACAAAACgoKKioAEjQA
CigAAAFRPsxc
'/*!*/;
/*!50616 SET @@SESSION.GTID_NEXT='AUTOMATIC'*//*!*/;
# at 127
# at 198
# at 277
#261216  9:05:31 server id 1  end_log_pos 366 CRC32 0x6c91cae0 	Query	thread_id=15	exec_time=0	error_code=0
SET TIMESTAMP=1797411931/*!*/;
BEGIN
/*!*/;
# at 366
#261216  9:05:31 server id 1  end_log_pos 459 CRC32 0x70311ae2 	Table_map: `daily_shop`.`behavior_event` mapped to number 129
# at 459
#261216  9:05:31 server id 1  end_log_pos 570 CRC32 0x56eaa5ea 	Write_rows: table id 129 flags: STMT_END_F

BINLOG '
W1QiaxMBAAAAXQAAAMsBAAAAAIEAAAAAAAEACmRhaWx5X3Nob3AADmJlaGF2aW9yX2V2ZW50AAkI
Dw8PDw8SCA8NQAAAAQABAAEgAAMAApgAAQEAAgP8/wDiGjFw
W1Qiax4BAAAAbwAAADoCAAAAAIEAAAAAAAEAAgAJ//+AAFoAEAAAAAAABExJVkUBADEBADEBADEC
cHaZu6CRXya2JwBQVjoxOjE6NzM4MThjZGE2MGEwNDRjZGJmMzM5YmU3NjZlM2U2ZmbqpepW
'/*!*/;
# at 570
#261216  9:05:31 server id 1  end_log_pos 601 CRC32 0xfdf093fd 	Xid = 857
COMMIT/*!*/;
# at 601
#261216  9:05:32 server id 1  end_log_pos 648 CRC32 0x331512f5 	Rotate to mysql-bin.000007  pos: 4
# at 4
#261216  9:05:32 server id 1  end_log_pos 127 CRC32 0x92329bfa 	Start: binlog v 4, server v 8.4.13 created 261216  9:05:32
BINLOG '
XFQiaw8BAAAAewAAAH8AAAAAAAQAOC40LjEzAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
AAAAAAAAAAAAAAAAAAAAAAAAEwANAAgAAAAABAAEAAAAYwAEGggAAAAAAAACAAAACgoKKioAEjQA
CigAAAH6mzKS
'/*!*/;
/*!50616 SET @@SESSION.GTID_NEXT='AUTOMATIC'*//*!*/;
# at 127
# at 198
# at 277
#261216  9:05:32 server id 1  end_log_pos 366 CRC32 0x5e14dd67 	Query	thread_id=15	exec_time=0	error_code=0
SET TIMESTAMP=1797411932/*!*/;
BEGIN
/*!*/;
# at 366
#261216  9:05:32 server id 1  end_log_pos 459 CRC32 0x97f51c1b 	Table_map: `daily_shop`.`behavior_event` mapped to number 129
# at 459
#261216  9:05:32 server id 1  end_log_pos 570 CRC32 0xa7fd1451 	Write_rows: table id 129 flags: STMT_END_F

BINLOG '
XFQiaxMBAAAAXQAAAMsBAAAAAIEAAAAAAAEACmRhaWx5X3Nob3AADmJlaGF2aW9yX2V2ZW50AAkI
Dw8PDw8SCA8NQAAAAQABAAEgAAMAApgAAQEAAgP8/wAbHPWX
XFQiax4BAAAAbwAAADoCAAAAAIEAAAAAAAEAAgAJ//+AAFsAEAAAAAAABExJVkUBADEBADEBADEC
cHaZu6CRYAuaJwBQVjoxOjE6MTlhY2NhNjU3NTlmNDE0YWI5MTU1ZmY0M2VkM2JiNzFRFP2n
'/*!*/;
# at 570
#261216  9:05:32 server id 1  end_log_pos 601 CRC32 0xbf629434 	Xid = 871
COMMIT/*!*/;
DELIMITER ;
# End of log file
/*!50003 SET COMPLETION_TYPE=@OLD_COMPLETION_TYPE*/;
/*!50530 SET @@SESSION.PSEUDO_SLAVE_MODE=0*/;
