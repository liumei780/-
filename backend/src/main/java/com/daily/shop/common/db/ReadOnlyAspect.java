package com.daily.shop.common.db;

import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.AnnotationUtils;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.lang.reflect.Method;

@Aspect
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 10)
public class ReadOnlyAspect {

    @Around("@annotation(readOnly)")
    public Object routeToReplica(ProceedingJoinPoint pjp, ReadOnly readOnly) throws Throwable {
        Db previous = DataSourceContext.get();
        if (previous != null) {
            // 调用方已固定本次请求的实际读库路径，不再二次判断
            return pjp.proceed();
        }
        Method method = ((org.aspectj.lang.reflect.MethodSignature) pjp.getSignature()).getMethod();
        boolean transactional = AnnotationUtils.findAnnotation(method, Transactional.class) != null
                || AnnotationUtils.findAnnotation(pjp.getTarget().getClass(), Transactional.class) != null;
        DataSourceContext.set(transactional ? Db.PRIMARY : Db.REPLICA);
        try {
            return pjp.proceed();
        } finally {
            DataSourceContext.restore(null);
        }
    }
}
