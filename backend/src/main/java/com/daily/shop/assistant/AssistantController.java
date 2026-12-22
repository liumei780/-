package com.daily.shop.assistant;

import com.daily.shop.auth.RequireRole;
import com.daily.shop.common.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/v1/ops/assistant")
@RequireRole("OPS")
public class AssistantController {
    private final AssistantService assistantService;

    public AssistantController(AssistantService assistantService) {
        this.assistantService = assistantService;
    }

    @PostMapping("/query")
    @Operation(summary = "运营 AI 助手", description = "自然语言 → 只读统计工具 → 聚合结果，返回工具、筛选条件与行数据")
    public ApiResponse<Map<String, Object>> query(@Valid @RequestBody QueryRequest request) {
        return ApiResponse.ok(assistantService.query(request.question(), request.source(), request.from(), request.to(),
                request.eventType(), request.itemKey(), request.categoryKey(), request.subjectKey(), request.hour(),
                request.context()));
    }

    public record QueryRequest(@NotBlank @Size(max = 500) String question,
                               String source, String from, String to,
                               String eventType, String itemKey,
                               String categoryKey, String subjectKey, Integer hour,
                               Map<String, Object> context) {
    }
}
