package com.daily.shop.assistant;

import com.daily.shop.common.ApiException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * OpenAI-compatible Chat Completions + tools 调用。配置 MODEL_BASE_URL / MODEL_NAME / MODEL_API_KEY
 * 后启用；未配置时由 RuleBasedPlanner 接管，不影响统计工具与业务主链路。
 */
@Component
public class AssistantModelClient {
    private static final Logger log = LoggerFactory.getLogger(AssistantModelClient.class);
    private static final String SYSTEM_PROMPT = """
            你是日用百货店「日常优选」的运营数据助手。只能查询本店 LIVE 数据，只能通过六个只读工具
            （countByType/trendByDay/topCategories/topProducts/completedSales/purchasePeaks），
            不得编造数字，不得生成或执行 SQL。日期按北京时间（UTC+8）解释，from/to 为带偏移量的 ISO 8601 左闭右开。
            用户消息会附带页面结构化筛选（日期范围、行为、商品编号、分类、用户、小时）和商品目录；
            显式提问优先，未提及的日期/筛选可继承页面上下文；明确未知商品必须提示未找到，不得用页面商品或全店替代。
            工具返回 rows 后只基于真实数字用中文回答，并说明实际时间范围、筛选、口径；无数据时如实说明无记录，不得虚报高峰。
            """;

    private final ObjectMapper objectMapper;
    private final HttpClient httpClient;
    private final AssistantToolService toolService;
    private final String baseUrl;
    private final String model;
    private final String apiKey;
    private final int timeoutSeconds;
    private final int maxToolCalls;

    public AssistantModelClient(ObjectMapper objectMapper, AssistantToolService toolService,
                                @Value("${app.assistant.base-url:}") String baseUrl,
                                @Value("${app.assistant.model:}") String model,
                                @Value("${app.assistant.api-key:}") String apiKey,
                                @Value("${app.assistant.timeout-seconds:30}") int timeoutSeconds,
                                @Value("${app.assistant.max-tool-calls:2}") int maxToolCalls) {
        this.objectMapper = objectMapper;
        this.toolService = toolService;
        this.baseUrl = baseUrl == null ? "" : baseUrl.trim();
        this.model = model == null ? "" : model.trim();
        this.apiKey = apiKey == null ? "" : apiKey.trim();
        this.timeoutSeconds = timeoutSeconds;
        this.maxToolCalls = Math.max(1, maxToolCalls);
        this.httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(5))
                .build();
    }

    public boolean configured() {
        return !baseUrl.isBlank() && !model.isBlank()
                && (!isDeepSeekEndpoint(baseUrl) || !apiKey.isBlank());
    }

    public ModelReply converse(String question, String source) {
        return converse(question, source, Map.of());
    }

    public ModelReply converse(String question, String source, Map<String, Object> context) {
        Instant deadline = Instant.now().plusSeconds(timeoutSeconds);
        List<ObjectNode> messages = new ArrayList<>();
        String ctxJson = "{}";
        try { ctxJson = objectMapper.writeValueAsString(context == null ? Map.of() : context); } catch (Exception ignored) {}
        messages.add(message("system", SYSTEM_PROMPT + "\n只允许 source=LIVE；页面上下文与商品目录：" + ctxJson));
        messages.add(message("user", question));

        String lastTool = null;
        AssistantToolService.ToolExecution lastExecution = null;
        for (int call = 0; call < maxToolCalls; call++) {
            JsonNode response = post(messages, deadline);
            JsonNode message = response.path("choices").path(0).path("message");
            if (message.isMissingNode() || message.isNull()) {
                throw new ModelException("MODEL_BAD_RESPONSE", "模型未返回 message");
            }
            JsonNode toolCalls = message.path("tool_calls");
            if (toolCalls.isArray() && !toolCalls.isEmpty()) {
                JsonNode toolCall = toolCalls.get(0);
                String toolName = toolCall.path("function").path("name").asText(null);
                JsonNode argumentsNode = toolCall.path("function").path("arguments");
                String arguments = argumentsNode.isTextual() ? argumentsNode.asText()
                        : argumentsNode.toString();
                String callId = toolCall.path("id").asText("call_" + call);
                Map<String, Object> args;
                try {
                    args = objectMapper.readValue(arguments,
                            new com.fasterxml.jackson.core.type.TypeReference<LinkedHashMap<String, Object>>() {
                            });
                } catch (Exception e) {
                    return new ModelReply("模型返回的工具参数不是合法 JSON。", toolName, null,
                            "BAD_TOOL_ARGUMENTS");
                }
                try {
                    args.put("source", "LIVE");
                    if (context != null) {
                        if (!args.containsKey("from") && context.get("from") != null) args.put("from", context.get("from"));
                        if (!args.containsKey("to") && context.get("to") != null) args.put("to", context.get("to"));
                        if (!args.containsKey("type") && context.get("eventType") != null) args.put("type", context.get("eventType"));
                        if (!args.containsKey("categoryKey") && context.get("categoryKey") != null) args.put("categoryKey", context.get("categoryKey"));
                        if (!args.containsKey("subjectKey") && context.get("subjectKey") != null) args.put("subjectKey", context.get("subjectKey"));
                        if (!args.containsKey("hour") && context.get("hour") != null) args.put("hour", context.get("hour"));
                    }
                    lastExecution = toolService.execute(toolName, args);
                    lastTool = toolName;
                } catch (ApiException e) {
                    return new ModelReply("工具参数校验失败：" + e.getMessage(), toolName, null,
                            e.code());
                }
                // 保留模型原始 assistant 消息，再追加 tool 结果
                ObjectNode assistant = objectMapper.createObjectNode();
                assistant.put("role", "assistant");
                assistant.set("tool_calls", toolCalls);
                messages.add(assistant);
                ObjectNode toolMessage = objectMapper.createObjectNode();
                toolMessage.put("role", "tool");
                toolMessage.put("tool_call_id", callId);
                ObjectNode payload = objectMapper.createObjectNode();
                payload.put("tool", lastExecution.tool());
                payload.set("filters", objectMapper.valueToTree(lastExecution.filters()));
                payload.set("rows", objectMapper.valueToTree(lastExecution.rows()));
                try {
                    toolMessage.put("content", objectMapper.writeValueAsString(payload));
                } catch (com.fasterxml.jackson.core.JsonProcessingException e) {
                    throw new ModelException("MODEL_BAD_RESPONSE", "工具结果序列化失败");
                }
                messages.add(toolMessage);
                continue;
            }
            String content = message.path("content").asText("");
            return new ModelReply(content.isBlank() ? null : content, lastTool, lastExecution, null);
        }
        return new ModelReply(null, lastTool, lastExecution, null);
    }

    private JsonNode post(List<ObjectNode> messages, Instant deadline) {
        long remaining = Duration.between(Instant.now(), deadline).toMillis();
        if (remaining <= 0) {
            throw new ModelException("MODEL_TIMEOUT", "模型调用超时（" + timeoutSeconds + " 秒）");
        }
        ObjectNode root = requestBody(messages);
        try {
            HttpRequest.Builder builder = HttpRequest.newBuilder()
                    .uri(URI.create(endpoint()))
                    .timeout(Duration.ofMillis(Math.max(1000, remaining)))
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(objectMapper.writeValueAsString(root)));
            if (!apiKey.isBlank()) {
                builder.header("Authorization", "Bearer " + apiKey);
            }
            HttpResponse<String> response = httpClient.send(builder.build(),
                    HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() / 100 != 2) {
                String bodySnippet = response.body() == null ? "" : response.body().replaceAll("\s+", " ");
                if (bodySnippet.length() > 300) bodySnippet = bodySnippet.substring(0, 300);
                throw new ModelException("MODEL_HTTP_" + response.statusCode(),
                        "模型服务返回 HTTP " + response.statusCode() + (bodySnippet.isBlank() ? "" : "：" + bodySnippet));
            }
            return objectMapper.readTree(response.body());
        } catch (ModelException e) {
            throw e;
        } catch (java.net.http.HttpTimeoutException e) {
            throw new ModelException("MODEL_TIMEOUT", "模型调用超时");
        } catch (java.io.IOException | InterruptedException e) {
            if (e instanceof InterruptedException) {
                Thread.currentThread().interrupt();
            }
            throw new ModelException("MODEL_UNAVAILABLE", "模型服务不可达：" + e.getMessage());
        }
    }

    ObjectNode requestBody(List<ObjectNode> messages) {
        ObjectNode root = objectMapper.createObjectNode();
        root.put("model", model);
        ArrayNode messageArray = root.putArray("messages");
        messages.forEach(messageArray::add);
        root.set("tools", toolDefinitions());
        root.put("tool_choice", "auto");
        root.put("temperature", 0);
        // DeepSeek V4 defaults to thinking mode. With tools, that mode requires
        // replaying reasoning_content on the next request. This assistant only
        // needs short, read-only statistics, so use the documented non-thinking
        // mode for DeepSeek while retaining the generic compatible request.
        if (isDeepSeekEndpoint(baseUrl)) {
            root.putObject("thinking").put("type", "disabled");
        }
        return root;
    }

    private String endpoint() {
        String url = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        if (url.endsWith("/chat/completions")) {
            return url;
        }
        return url + "/chat/completions";
    }

    static boolean isDeepSeekEndpoint(String url) {
        return "api.deepseek.com".equalsIgnoreCase(URI.create(url).getHost());
    }

    private static ObjectNode message(String role, String content) {
        ObjectNode node = new com.fasterxml.jackson.databind.ObjectMapper().createObjectNode();
        node.put("role", role);
        node.put("content", content);
        return node;
    }

    private ArrayNode toolDefinitions() {
        ArrayNode tools = objectMapper.createArrayNode();
        tools.add(tool("countByType", "按本店行为类型统计次数；支持 type/itemKey/categoryKey/subjectKey/hour 过滤；问人数时设 distinctSubject=true。",
                schema(property("type", "行为类型", "pv", "fav", "cart", "buy"),
                        strProp("itemKey", "商品编号"), strProp("categoryKey", "分类编号"), strProp("subjectKey", "用户编号"), intProp("hour", 0, 23), boolProp("distinctSubject", "是否按顾客去重计数"))));
        tools.add(tool("trendByDay", "按北京时间自然日统计并补零；支持行为/商品/分类/用户/小时过滤。",
                schema(property("type", "行为类型", "pv", "fav", "cart", "buy"),
                        strProp("itemKey", "商品编号"), strProp("categoryKey", "分类编号"), strProp("subjectKey", "用户编号"), intProp("hour", 0, 23))));
        tools.add(tool("topCategories", "按次数返回热门类目；支持行为/商品/分类/用户/小时过滤、topK 与 sortDirection=desc/asc。",
                schema(property("type", "行为类型", "pv", "fav", "cart", "buy"), intProp("topK", 1, 20), property("sortDirection", "排序方向", "desc", "asc"))));
        tools.add(tool("topProducts", "按热门商品行为次数排行；支持 sortDirection=desc/asc；购买类型表示下单商品行事件，并非实售件数。",
                schema(property("type", "行为类型", "pv", "fav", "cart", "buy"), intProp("topK", 1, 20), property("sortDirection", "排序方向", "desc", "asc"))));
        tools.add(tool("completedSales", "按完成收款订单行统计实售件数/行数/金额；支持商品、分类、小时、topK/ranking 排行，sortBy=soldUnits/salesAmount，sortDirection=desc/asc。",
                schema(strProp("itemKey", "商品编号"), strProp("categoryKey", "分类编号"), intProp("hour", 0, 23), intProp("topK", 1, 20), boolProp("ranking", "是否按商品排行"), property("sortBy", "排行指标", "soldUnits", "salesAmount"), property("sortDirection", "排序方向", "desc", "asc"))));
        tools.add(tool("purchasePeaks", "按北京时间 24 小时桶统计行为高峰并补零；支持行为/商品/分类/用户/小时过滤。",
                schema(property("type", "行为类型", "pv", "fav", "cart", "buy"), strProp("itemKey", "商品编号"), strProp("categoryKey", "分类编号"), strProp("subjectKey", "用户编号"), intProp("hour", 0, 23))));
        return tools;
    }

    private ObjectNode strProp(String name, String desc) { ObjectNode n=objectMapper.createObjectNode(); n.put("type","string"); n.put("description",desc); ObjectNode w=objectMapper.createObjectNode(); w.set(name,n); return w; }
    private ObjectNode intProp(String name, int min, int max) { ObjectNode n=objectMapper.createObjectNode(); n.put("type","integer"); n.put("minimum",min); n.put("maximum",max); ObjectNode w=objectMapper.createObjectNode(); w.set(name,n); return w; }
    private ObjectNode boolProp(String name, String desc) { ObjectNode n=objectMapper.createObjectNode(); n.put("type","boolean"); n.put("description",desc); ObjectNode w=objectMapper.createObjectNode(); w.set(name,n); return w; }

    private ObjectNode tool(String name, String description, ObjectNode parameters) {
        ObjectNode tool = objectMapper.createObjectNode();
        tool.put("type", "function");
        ObjectNode function = tool.putObject("function");
        function.put("name", name);
        function.put("description", description);
        function.set("parameters", parameters);
        return tool;
    }

    private ObjectNode schema(ObjectNode... extraProperties) {
        ObjectNode schema = objectMapper.createObjectNode();
        schema.put("type", "object");
        ObjectNode properties = schema.putObject("properties");
        properties.set("source", enumProperty("来源", "LIVE"));
        ObjectNode from = objectMapper.createObjectNode();
        from.put("type", "string");
        from.put("description", "左闭起点，ISO 8601 带偏移量（建议 UTC），北京时间日期需换算");
        properties.set("from", from);
        ObjectNode to = objectMapper.createObjectNode();
        to.put("type", "string");
        to.put("description", "右开终点，ISO 8601 带偏移量（建议 UTC）");
        properties.set("to", to);
        for (ObjectNode extra : extraProperties) {
            extra.fields().forEachRemaining(entry -> properties.set(entry.getKey(), entry.getValue()));
        }
        ArrayNode required = schema.putArray("required");
        required.add("source");
        required.add("from");
        required.add("to");
        return schema;
    }

    private ObjectNode requiredSourceTime() {
        return objectMapper.createObjectNode();
    }

    private ObjectNode property(String name, String description, String... values) {
        ObjectNode wrapper = objectMapper.createObjectNode();
        wrapper.set(name, enumProperty(description, values));
        return wrapper;
    }

    private ObjectNode enumProperty(String description, String... values) {
        ObjectNode node = objectMapper.createObjectNode();
        node.put("type", "string");
        node.put("description", description);
        ArrayNode enums = node.putArray("enum");
        for (String value : values) {
            enums.add(value);
        }
        return node;
    }

    public record ModelReply(String answer, String tool,
                             AssistantToolService.ToolExecution execution, String error) {
    }

    public static class ModelException extends RuntimeException {
        private final String code;

        public ModelException(String code, String message) {
            super(message);
            this.code = code;
        }

        public String code() {
            return code;
        }
    }
}
