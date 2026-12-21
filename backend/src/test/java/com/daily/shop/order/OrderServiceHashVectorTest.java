package com.daily.shop.order;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;

class OrderServiceHashVectorTest {
    @Test
    void sharedRequestHashVectorsMatchJavaNormalize() throws Exception {
        Path fixture = Path.of("..", "tests", "fixtures", "request_hash_vectors.json");
        JsonNode root = new ObjectMapper().readTree(Files.readString(fixture));
        for (JsonNode v : root.get("vectors")) {
            String requestKey = "vector-test-key";
            List<OrderService.CheckoutRequest.Item> items = new ArrayList<>();
            for (JsonNode it : v.get("items")) {
                items.add(new OrderService.CheckoutRequest.Item(it.get(0).asText(), it.get(1).asInt()));
            }
            OrderService.NormalizedItems normalized = OrderService.normalize(
                    new OrderService.CheckoutRequest(requestKey, items));
            assertEquals(v.get("sha256").asText(), normalized.hash());
        }
    }
}
