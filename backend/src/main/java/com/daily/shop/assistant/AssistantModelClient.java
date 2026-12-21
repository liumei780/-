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
            你是日用百货店「日常优选」的运营数据助手。你只能通过提供的三个只读工具查询
            behavior_event 表，不得编造数字，不得生成或执行任意 SQL。所有日期按北京时间
            （UTC+8）解释，工具参数 from/to 使用带偏移量的 ISO 8601，左闭右开。
            历史来源 TIANCHI 的数据窗口是北京时间 2017-11-25 至 2017-12-03；LIVE 是本站实时事件。
            用户问题若缺少统计时间或口径，先追问，不要猜测。
            工具返回 rows 后，必须基于 rows 中的真实数字用中文简洁回答，并说明统计口径。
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
        Instant deadline = Instant.now().plusSeconds(timeoutSeconds);
        List<ObjectNode> messages = new ArrayList<>();
        messages.add(message("system", SYSTEM_PROMPT + "\n默认 source=" + (source == null ? "TIANCHI" : source)));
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
                throw new ModelException("MODEL_HTTP_" + response.statusCode(),
                        "模型服务返回 HTTP " + response.statusCode());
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
        tools.add(tool("countByType", "按行为类型统计次数；指定类型无结果时返回 0。",
                schema(requiredSourceTime(), property("type", "行为类型",
                        "pv", "fav", "cart", "buy"))));
        tools.add(tool("trendByDay", "按北京时间自然日分组统计，补齐零值。",
                schema(requiredSourceTime(), property("type", "行为类型",
                        "pv", "fav", "cart", "buy"))));
        ObjectNode topSchema = schema(requiredSourceTime(),
                property("type", "行为类型", "pv", "fav", "cart", "buy"));
        ObjectNode topK = objectMapper.createObjectNode();
        topK.put("type", "integer");
        topK.put("minimum", 1);
        topK.put("maximum", 20);
        topK.put("description", "返回前 N 个类目");
        ((ObjectNode) topSchema.get("properties")).set("topK", topK);
        tools.add(tool("topCategories", "按次数降序、类目标识升序返回热门类目。", topSchema));
        return tools;
    }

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
        properties.set("source", enumProperty("来源", "TIANCHI", "LIVE"));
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
