package com.daily.shop.auth;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface UserMapper {
    UserAccount findByLoginName(@Param("loginName") String loginName);

    UserAccount findById(@Param("id") long id);
}
