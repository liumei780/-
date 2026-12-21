package com.daily.shop.assistant;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

class DeepSeekModelClientTest {
    @Test
    void deepSeekApiHostSelectsNonThinkingMode() {
        assertTrue(AssistantModelClient.isDeepSeekEndpoint("https://api.deepseek.com"));
        assertTrue(AssistantModelClient.isDeepSeekEndpoint("https://API.DEEPSEEK.COM/v1"));
        assertFalse(AssistantModelClient.isDeepSeekEndpoint("https://example.com"));
        assertFalse(AssistantModelClient.isDeepSeekEndpoint("https://api.deepseek.com.example.org"));
    }

    @Test
    void deepSeekRequestDisablesThinkingWithoutChangingOtherProviders() {
        var mapper = new ObjectMapper();
        var deepSeek = new AssistantModelClient(mapper, null,
                "https://api.deepseek.com", "deepseek-v4-pro", "test", 30, 2);
        var other = new AssistantModelClient(mapper, null,
                "https://example.com", "example-model", "test", 30, 2);
        var withoutKey = new AssistantModelClient(mapper, null,
                "https://api.deepseek.com", "deepseek-v4-pro", "", 30, 2);
        var body = deepSeek.requestBody(List.of());
        assertEquals("disabled", body.path("thinking").path("type").asText());
        assertEquals("deepseek-v4-pro", body.path("model").asText());
        assertEquals(3, body.path("tools").size());
        assertFalse(other.requestBody(List.of()).has("thinking"));
        assertTrue(deepSeek.configured());
        assertFalse(withoutKey.configured());
    }
}
