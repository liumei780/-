package com.daily.shop.common;

import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.temporal.ChronoUnit;

public final class TimeUtil {
    public static final ZoneId BEIJING = ZoneId.of("Asia/Shanghai");
    public static final ZoneOffset UTC = ZoneOffset.UTC;
    private static final DateTimeFormatter ISO_UTC =
            DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'").withZone(UTC);

    private TimeUtil() {
    }

    public static LocalDateTime nowUtc() {
        return LocalDateTime.now(UTC).truncatedTo(ChronoUnit.MILLIS);
    }

    /** 解析带偏移量的 ISO 8601，返回 UTC 本地时间。 */
    public static LocalDateTime parseUtc(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        try {
            return OffsetDateTime.parse(value)
                    .withOffsetSameInstant(UTC)
                    .toLocalDateTime()
                    .truncatedTo(ChronoUnit.MILLIS);
        } catch (DateTimeParseException e) {
            try {
                // 兼容不带偏移量的输入，按 UTC 处理
                return LocalDateTime.parse(value).truncatedTo(ChronoUnit.MILLIS);
            } catch (DateTimeParseException ex) {
                throw ApiException.badRequest("INVALID_TIME", "时间格式必须为带偏移量的 ISO 8601：" + value);
            }
        }
    }

    public static String formatUtc(LocalDateTime utc) {
        if (utc == null) {
            return null;
        }
        return ISO_UTC.format(utc.toInstant(UTC));
    }

    public static long epochMilli(LocalDateTime utc) {
        return utc.toInstant(UTC).toEpochMilli();
    }

    public static LocalDateTime fromEpochMilli(long epochMilli) {
        return LocalDateTime.ofInstant(Instant.ofEpochMilli(epochMilli), UTC);
    }

    public static LocalDateTime beijingDayStartUtc(LocalDate date) {
        return date.atStartOfDay(BEIJING).withZoneSameInstant(UTC).toLocalDateTime();
    }

    public static LocalDate beijingDate(LocalDateTime utc) {
        return utc.atZone(UTC).withZoneSameInstant(BEIJING).toLocalDate();
    }

    public static String toJavaDateString(LocalDateTime utc) {
        return beijingDate(utc).toString();
    }
}
