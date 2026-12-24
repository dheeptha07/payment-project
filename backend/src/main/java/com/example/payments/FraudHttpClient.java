package com.example.payments;

import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

/** Configures bounded connection and response waits for the fraud service. */
final class FraudHttpClient {
  private static final int CONNECT_TIMEOUT_MS = 3_000;
  private static final int READ_TIMEOUT_MS = 3_000;

  private FraudHttpClient() {}

  static RestClient create(String baseUrl) {
    return create(baseUrl, CONNECT_TIMEOUT_MS, READ_TIMEOUT_MS);
  }

  static RestClient create(String baseUrl, int connectTimeoutMs, int readTimeoutMs) {
    if (connectTimeoutMs <= 0 || readTimeoutMs <= 0) {
      throw new IllegalArgumentException("Timeouts must be positive");
    }
    var factory = new SimpleClientHttpRequestFactory();
    factory.setConnectTimeout(connectTimeoutMs);
    factory.setReadTimeout(readTimeoutMs);
    return RestClient.builder().baseUrl(baseUrl).requestFactory(factory).build();
  }
}
