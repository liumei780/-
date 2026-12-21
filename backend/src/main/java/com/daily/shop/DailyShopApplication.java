package com.daily.shop;

import org.apache.ibatis.annotations.Mapper;
import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableAsync;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication
@MapperScan(basePackages = "com.daily.shop", annotationClass = Mapper.class)
@EnableAsync
@EnableScheduling
public class DailyShopApplication {
    public static void main(String[] args) {
        SpringApplication.run(DailyShopApplication.class, args);
    }
}
